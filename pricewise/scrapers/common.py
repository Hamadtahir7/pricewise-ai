"""Small defensive helpers shared by the independent HTML scrapers."""
from __future__ import annotations

import asyncio
import math
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "PriceWiseUniversity/1.0 (+educational product comparison)"
ALLOWED_ORIGINS = frozenset({"https://books.toscrape.com", "https://webscraper.io"})
MAX_HTML_BYTES = 2_000_000


class ScrapingError(Exception):
    """A source cannot be fetched safely or is temporarily unavailable."""


def parse_money(value: object) -> tuple[float, str | None] | None:
    """Parse one positive amount and retain its explicit currency, if present."""
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip().replace("\xa0", " ")
    # Prices on the supported English-language sites use commas as thousands separators.
    match = re.fullmatch(
        r"(?:(USD|GBP|[$£]|Â£)\s*)?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)(?:\s*(USD|GBP))?",
        text, flags=re.IGNORECASE,
    )
    if not match:
        return None
    prefix, number, suffix = match.groups()
    currencies = {"GBP" if marker.upper() in {"GBP", "£", "Â£"} else "USD"
                  for marker in (prefix, suffix) if marker}
    if len(currencies) > 1:
        return None
    try:
        amount = Decimal(number.replace(",", ""))
    except InvalidOperation:
        return None
    if not amount.is_finite() or not 0 < amount <= 1_000_000_000:
        return None
    return float(amount), next(iter(currencies), None)


def parse_price(value: object, *, expected_currency: str | None = None) -> float | None:
    """Reject prices that contradict the fixed currency of a scraper."""
    parsed = parse_money(value)
    if parsed is None:
        return None
    amount, currency = parsed
    if expected_currency and currency and currency != expected_currency:
        return None
    return amount


def safe_web_url(value: object, base_url: str = "", *, same_origin: bool = False) -> str | None:
    """Reject executable, credential-bearing, malformed, and optionally off-site links."""
    if not isinstance(value, str) or not value.strip() or any(c.isspace() for c in value):
        return None
    try:
        joined = urljoin(base_url, value.strip())
        parsed = urlsplit(joined)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            return None
        if parsed.port not in {None, 80, 443}:
            return None
        if same_origin:
            base = urlsplit(base_url)
            if (parsed.scheme, parsed.netloc) != (base.scheme, base.netloc):
                return None
        return joined
    except ValueError:
        return None


def query_matches(query: str, title: str, category: str) -> bool:
    """Match meaningful words; broad category searches include that category's products."""
    aliases = {
        "books": "book", "notebook": "laptop", "notebooks": "laptop", "laptops": "laptop",
        "computers": "laptop", "computer": "laptop", "smartphone": "phone",
        "smartphones": "phone", "phones": "phone", "tablets": "tablet",
    }
    tokens = [aliases.get(word, word) for word in re.findall(r"\w+", query.lower())
              if len(word) > 1 or word.isdigit()]
    if not tokens:
        return False
    haystack = {aliases.get(word, word) for word in re.findall(r"\w+", f"{title} {category}".lower())}
    broad = {"electronics", "technology", "all", "products"}
    for token in tokens:
        if token in broad and category != "books":
            continue
        # Model numbers must match as a whole: S2 is not S20, and 9 is not 90.
        if any(char.isdigit() for char in token):
            if token not in haystack:
                return False
        elif not any(word.startswith(token) for word in haystack):
            return False
    return True


class AccessPolicy:
    """Fail closed on robots/network errors; rate-limit each fixed, allowed origin.

    HTTP redirects are deliberately refused, so an external site's redirects cannot
    turn this scraper into an arbitrary-URL fetcher. A 404/410 robots file means no
    published robots rules, as defined by the robots protocol. Other failures block.
    """

    def __init__(self, client: httpx.AsyncClient, *, min_interval: float = 0.5, concurrency: int = 3, timeout: float = 10):
        self.client = client
        self.semaphore = asyncio.Semaphore(max(1, min(concurrency, 6)))
        self.min_interval = max(0.0, min(min_interval, 30.0))
        timeout = max(1.0, min(timeout, 30.0))
        self.timeout = httpx.Timeout(timeout, connect=min(timeout, 5.0))
        self._robots: dict[str, RobotFileParser] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_request: dict[str, float] = {}

    @staticmethod
    def origin_for(url: str) -> str:
        parsed = urlsplit(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in ALLOWED_ORIGINS or parsed.username or parsed.password:
            raise ScrapingError("This website is not an approved scraping source.")
        return origin

    async def _request(self, url: str, interval: float) -> httpx.Response:
        origin = self.origin_for(url)
        remaining = self._last_request.get(origin, 0) + interval - time.monotonic()
        if remaining > 0:
            await asyncio.sleep(remaining)
        try:
            async with self.semaphore:
                # Explicit overrides are necessary even when a caller supplies a client.
                async with self.client.stream("GET", url, follow_redirects=False,
                                              headers={"User-Agent": USER_AGENT},
                                              timeout=self.timeout) as response:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_HTML_BYTES:
                            raise ScrapingError("Source response exceeded the safe size limit.")
                    # aiter_bytes() has already decoded gzip/br. Preserve metadata
                    # without asking HTTPX to decompress these bytes a second time.
                    headers = {key: value for key, value in response.headers.items()
                               if key.lower() not in {"content-encoding", "content-length"}}
                    return httpx.Response(response.status_code, headers=headers,
                                          content=bytes(body), request=response.request)
        except httpx.TimeoutException:
            raise ScrapingError("Source could not be reached before the timeout. Try again later.") from None
        except httpx.HTTPError:
            # Never include an exception URL here: other providers use credential params.
            raise ScrapingError("Source could not be reached. Please try again later.") from None
        finally:
            self._last_request[origin] = time.monotonic()

    async def fetch_html(self, url: str) -> str:
        origin = self.origin_for(url)
        lock = self._locks.setdefault(origin, asyncio.Lock())
        async with lock:
            if origin not in self._robots:
                response = await self._request(f"{origin}/robots.txt", self.min_interval)
                parser = RobotFileParser()
                if response.status_code in {404, 410}:
                    parser.parse(["User-agent: *", "Allow: /"])
                elif response.status_code == 200:
                    if "<html" in response.text[:512].lower():
                        raise ScrapingError("The website did not provide a valid robots policy.")
                    parser.parse(response.text.splitlines())
                else:
                    raise ScrapingError("Website access policy could not be verified.")
                self._robots[origin] = parser
            parser = self._robots[origin]
            if not parser.can_fetch(USER_AGENT, url):
                raise ScrapingError("Website robots rules do not permit this page to be scraped.")
            delay = parser.crawl_delay(USER_AGENT) or parser.crawl_delay("*") or 0
            rate = parser.request_rate(USER_AGENT) or parser.request_rate("*")
            interval = max(self.min_interval, float(delay))
            if rate and rate.requests > 0:
                interval = max(interval, rate.seconds / rate.requests)
            if not math.isfinite(interval) or interval > 30:
                raise ScrapingError("Website crawl limits require a slower, separately configured job.")
            response = await self._request(url, interval)
            if response.status_code == 429:
                raise ScrapingError("The website is limiting requests. Try again later.")
            if 500 <= response.status_code < 600:
                raise ScrapingError("The website is temporarily unavailable. Try again later.")
            if response.status_code != 200:
                raise ScrapingError("The website declined the request or returned an unavailable page.")
            content_type = response.headers.get("content-type", "text/html")
            if "html" not in content_type.lower():
                raise ScrapingError("Source returned an unexpected document type.")
            # Both supported websites publish UTF-8 HTML; avoid the mojibake pound sign
            # caused by older incorrect HTTP charset headers on Books to Scrape.
            return response.content.decode("utf-8", errors="replace")
