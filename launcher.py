"""Launch the local PriceWise server from Python or a frozen executable."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import sys
from threading import Thread
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
import webbrowser

from dotenv import load_dotenv
from waitress import create_server

from pricewise import create_app

LOGGER = logging.getLogger(__name__)


def valid_port(value: str) -> int:
    """Reject invalid ports before creating the database or binding a socket."""
    try:
        port = int(value)
    except (TypeError, ValueError) as error:
        raise argparse.ArgumentTypeError("Port must be an integer.") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535.")
    return port


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run PriceWise AI locally.")
    parser.add_argument(
        "--port", type=valid_port, default=os.getenv("PRICEWISE_PORT", "5000"),
        help="Local server port (default: PRICEWISE_PORT or 5000).",
    )
    parser.add_argument(
        "--no-browser", action="store_true",
        help="Start the server without opening a browser.",
    )
    return parser.parse_args(argv)


def open_browser_when_ready(base_url: str, timeout: float = 20.0) -> bool:
    """Open the browser only after this server answers its health endpoint."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urlopen(f"{base_url}/api/health", timeout=1.0) as response:
                healthy = response.status == 200 and json.load(response).get("status") == "ok"
            if healthy:
                opened = webbrowser.open(base_url, new=2)
                if not opened:
                    LOGGER.warning("Open %s in your browser to use PriceWise.", base_url)
                return opened
        except (HTTPError, URLError, OSError, ValueError, AttributeError):
            pass
        time.sleep(0.2)
    LOGGER.warning("Browser startup timed out. Open %s after the server is ready.", base_url)
    return False


def main(argv: list[str] | None = None) -> int:
    """Initialize the application and serve it on the loopback interface."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    environment_directory = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    load_dotenv(environment_directory / ".env", override=False)
    arguments = parse_arguments(argv)
    os.environ["PRICEWISE_PORT"] = str(arguments.port)
    app = create_app()
    base_url = f"http://127.0.0.1:{arguments.port}"
    try:
        # Binding happens before opening the browser, so a conflicting process
        # cannot accidentally receive the user's PriceWise session.
        server = create_server(app, host="127.0.0.1", port=arguments.port, threads=8)
    except OSError:
        LOGGER.exception("Cannot start PriceWise at %s. Try --port 5050.", base_url)
        return 1
    browser_enabled = os.getenv("PRICEWISE_OPEN_BROWSER", "1").strip().lower() not in {
        "0", "false", "no", "off",
    }
    if browser_enabled and not arguments.no_browser:
        Thread(target=open_browser_when_ready, args=(base_url,), daemon=True).start()
    LOGGER.info("PriceWise is available at %s. Press Ctrl+C to close the server.", base_url)
    try:
        server.run()
    except KeyboardInterrupt:
        LOGGER.info("Closing PriceWise.")
    finally:
        server.close()
        scheduler = app.extensions.get("scheduler")
        if scheduler is not None and scheduler.running:
            scheduler.shutdown(wait=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
