"""Environment configuration and writable paths for source and frozen builds."""
from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv


def user_data_directory() -> Path:
    configured = os.getenv("PRICEWISE_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "PriceWise"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/PriceWise"
    return Path(os.getenv("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "pricewise"


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(int(default))).lower() in {"1", "true", "yes", "on"}


def load_config() -> dict:
    # An executable uses an explicit adjacent .env, never a random working directory.
    env_path = Path(sys.executable).parent / ".env" if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1] / ".env"
    load_dotenv(env_path, override=False)
    return {
        "DATA_DIR": user_data_directory(),
        "SECRET_KEY": os.getenv("PRICEWISE_SECRET_KEY") or None,
        "MODE": os.getenv("PRICEWISE_MODE", "demo").lower(),
        "COUNTRY_HEADER": os.getenv("PRICEWISE_COUNTRY_HEADER", ""),
        "SCHEDULER_ENABLED": env_bool("PRICEWISE_SCHEDULER_ENABLED", True),
        "SCRAPING_ENABLED": env_bool("PRICEWISE_SCRAPING_ENABLED", True),
        "SERPAPI_KEY": os.getenv("SERPAPI_KEY", ""),
        "HTTP_TIMEOUT": float(os.getenv("HTTP_TIMEOUT", "10")),
        "GOOGLE_CLIENT_ID": os.getenv("GOOGLE_CLIENT_ID", ""),
        "GOOGLE_CLIENT_SECRET": os.getenv("GOOGLE_CLIENT_SECRET", ""),
        "GOOGLE_CALLBACK_URL": os.getenv("GOOGLE_CALLBACK_URL", "http://127.0.0.1:5000/api/auth/google/callback"),
        "RESEND_API_KEY": os.getenv("RESEND_API_KEY", ""),
        "EMAIL_FROM": os.getenv("EMAIL_FROM", ""),
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SQLALCHEMY_ENGINE_OPTIONS": {"connect_args": {"timeout": 20}},
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "MAX_CONTENT_LENGTH": 64 * 1024,
        "CSRF_ENABLED": True,
    }


def persistent_secret(directory: Path) -> str:
    path = directory / "session.key"
    try:
        with path.open("x", encoding="utf-8") as handle:
            path.chmod(0o600)
            handle.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    key = path.read_text(encoding="utf-8").strip()
    if len(key) < 32:
        raise ValueError("The saved session key is invalid; remove session.key to generate a new one.")
    return key
