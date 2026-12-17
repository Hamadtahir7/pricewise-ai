"""Session and explicit bearer authentication with CSRF protection for browsers."""
from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict
from functools import wraps

from flask import current_app, g, request, session
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.exceptions import BadRequest, Unauthorized, TooManyRequests

from pricewise.models import db, User


def csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def bearer_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.secret_key, salt="pricewise-api-v1")


def issue_token(user: User) -> str:
    return bearer_serializer().dumps({"user_id": user.id})


def establish_session(user: User) -> None:
    session.clear()
    session["user_id"] = user.id
    csrf_token()


def load_user_and_check_csrf() -> None:
    g.user = None
    g.bearer_authenticated = False
    authorization = request.headers.get("Authorization", "")
    if authorization:
        if not authorization.startswith("Bearer "):
            raise Unauthorized("Use a Bearer authorization token.")
        try:
            payload = bearer_serializer().loads(authorization[7:], max_age=7 * 24 * 3600)
            g.user = db.session.get(User, payload["user_id"])
            g.bearer_authenticated = g.user is not None
        except (BadSignature, SignatureExpired, KeyError, TypeError):
            raise Unauthorized("Your API token is invalid or expired.") from None
        if g.user is None:
            raise Unauthorized("Your account is unavailable.")
    elif session.get("user_id"):
        g.user = db.session.get(User, session["user_id"])
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and current_app.config["CSRF_ENABLED"] and not g.bearer_authenticated:
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
        expected = session.get("csrf_token")
        if not isinstance(supplied, str) or not expected or not secrets.compare_digest(supplied, expected):
            raise BadRequest("Your form session expired. Reload the page and try again.")


def login_required(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        if g.user is None:
            raise Unauthorized("Please log in to use this feature.")
        return function(*args, **kwargs)
    return wrapped


class LoginLimiter:
    """Bound repeated password attempts on the local process without a service."""
    def __init__(self):
        self.attempts = defaultdict(list)
        self.lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self.lock:
            self.attempts = defaultdict(list, {k: [t for t in times if now - t < 300] for k, times in self.attempts.items() if times and now - times[-1] < 300})
            attempts = self.attempts[key]
            if len(attempts) >= 10:
                raise TooManyRequests("Too many sign-in attempts. Try again in five minutes.")
            attempts.append(now)
