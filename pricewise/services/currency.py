"""Display conversions only. Stored offers, history and alert thresholds stay native."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import lru_cache
from threading import Lock

import httpx
from babel import Locale
from babel.core import get_global
from babel.numbers import get_currency_precision, get_territory_currencies
from flask import current_app, request
from werkzeug.exceptions import BadRequest


@lru_cache(maxsize=1)
def countries():
    names = Locale.parse("en").territories
    result = {}
    for code, name in sorted(names.items(), key=lambda item: item[1]):
        if len(code) == 2 and code.isalpha():
            currencies = get_territory_currencies(code)
            if currencies:
                result[code] = (name, currencies[0])
    return result


def resolve_country():
    choices = countries()
    manual = request.args.get("country", "").upper()
    if manual:
        if manual not in choices:
            raise BadRequest("Choose a country from the list.")
        return manual
    # Enable this only behind a proxy which overwrites the country header.
    header = current_app.config.get("COUNTRY_HEADER")
    if header:
        code = request.headers.get(header, "").upper()
        if code in choices:
            return code
    zone = request.args.get("zone", "")
    zone = get_global("zone_aliases").get(zone, zone)
    code = get_global("zone_territories").get(zone)
    if code in choices:
        return code
    for language, quality in request.accept_languages:
        if quality:
            for part in language.split("-")[1:]:
                if len(part) == 1:
                    break
                if part.upper() in choices:
                    return part.upper()
    return "US"


class RateCache:
    """Share one daily USD snapshot across visitors, without sending visitor data."""

    def __init__(self):
        self.lock = Lock()
        self.rates = {}
        self.updated = 0
        self.retry_at = 0

    def snapshot(self):
        with self.lock:
            now = time.time()
            if now >= self.retry_at:
                try:
                    response = httpx.get("https://open.er-api.com/v6/latest/USD", timeout=4)
                    response.raise_for_status()
                    data = response.json()
                    if not isinstance(data, dict) or data.get("result") != "success" or data.get("base_code") != "USD":
                        raise ValueError("Unexpected exchange-rate response")
                    updated = int(data["time_last_update_unix"])
                    if not now - 48 * 3600 < updated <= now + 600 or not isinstance(data["rates"], dict):
                        raise ValueError("Invalid exchange-rate snapshot")
                    rates = {code: Decimal(str(value)) for code, value in data["rates"].items()}
                    if rates.get("USD") != 1 or not all(r.is_finite() and 0 < r < 10**10 for r in rates.values()):
                        raise ValueError("Invalid rate")
                    retry_at = max(now + 3600, min(int(data["time_next_update_unix"]), now + 86400))
                    self.rates, self.updated, self.retry_at = rates, updated, retry_at
                except (httpx.HTTPError, InvalidOperation, KeyError, ValueError, TypeError, OverflowError):
                    self.retry_at = now + 1800
                    current_app.logger.warning("Exchange rates unavailable. Keeping original listing currencies.")
            if not self.rates or now - self.updated >= 48 * 3600:
                return {}, None
            return self.rates, datetime.fromtimestamp(self.updated, timezone.utc).date().isoformat()


def conversion_factors(target, sources):
    """Return only the conversion factors needed by this page."""
    factors = {target: Decimal(1)} if target in sources else {}
    if not sources - {target}:
        return factors, None
    rates, date = current_app.extensions["currency_rates"].snapshot()
    if target in rates:
        factors.update({code: rates[target] / rates[code] for code in sources if code in rates})
    return factors, date


def converted_price(price, factor, currency):
    if price is None or factor is None:
        return None
    unit = Decimal(1).scaleb(-get_currency_precision(currency))
    return (Decimal(str(price)) * factor).quantize(unit, rounding=ROUND_HALF_UP)
