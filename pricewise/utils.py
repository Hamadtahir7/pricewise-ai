"""Small validation helpers shared by HTML routes, services, and the REST API."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
from werkzeug.exceptions import BadRequest


def clean_text(value, field: str, minimum: int = 1, maximum: int = 200) -> str:
    if not isinstance(value, str):
        raise BadRequest(f"{field} must be text.")
    result = " ".join(value.split())
    if not minimum <= len(result) <= maximum or any(ord(c) < 32 for c in result):
        raise BadRequest(f"{field} must contain {minimum}–{maximum} characters.")
    return result


def valid_email(value) -> str:
    email = clean_text(value, "Email", 3, 254).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise BadRequest("Enter a valid email address.")
    return email


def money(value, field: str = "Price") -> Decimal:
    if isinstance(value, bool):
        raise BadRequest(f"{field} must be a positive number.")
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result <= 0 or result > Decimal("999999999.99"):
            raise InvalidOperation
        result = result.quantize(Decimal("0.01"))
        if result <= 0:
            raise InvalidOperation
        return result
    except (InvalidOperation, ValueError, TypeError):
        raise BadRequest(f"{field} must be a positive number with at most two decimal places.") from None


def safe_url(value, allow_local: bool = False) -> str | None:
    if not isinstance(value, str):
        return None
    if allow_local and value.startswith("/static/") and not any(c in value for c in "\\\r\n"):
        return value
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password:
        return value
    return None


def local_return_path(value: str | None, default: str = "/dashboard") -> str:
    if value and value.startswith("/") and not value.startswith("//") and not any(c in value for c in "\\\r\n"):
        return value
    return default
