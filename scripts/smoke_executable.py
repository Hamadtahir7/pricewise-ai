"""Start the built executable and verify its bundled UI and persistent data.

Run on Windows with: python scripts/smoke_executable.py dist/PriceWise.exe
The script never opens a browser and cleans up the process and its test data.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener


def unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def wait_until_ready(base_url: str, process: subprocess.Popen, opener) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Executable exited early with code {process.returncode}.")
        try:
            with opener.open(f"{base_url}/api/health", timeout=1) as response:
                assert json.load(response)["status"] == "ok"
                break
        except (URLError, OSError):
            time.sleep(0.25)
    else:
        raise RuntimeError("Executable did not become healthy within 60 seconds.")


def verify_server(base_url: str, process: subprocess.Popen, opener) -> None:
    wait_until_ready(base_url, process, opener)
    with opener.open(base_url, timeout=5) as response:
        homepage = response.read().decode("utf-8")
        assert "PriceWise" in homepage
        assert "demo" in homepage.lower(), "Offline demo must be labelled."
        assert "Trending Deals" in homepage
    # Exercise bundled templates and the local static asset folder.
    with opener.open(f"{base_url}/login?tab=signup", timeout=5) as response:
        signup = response.read().decode("utf-8")
    for path in ("/static/images/logo.png", "/static/favicon.ico", "/search?q=headphones"):
        with opener.open(f"{base_url}{path}", timeout=10) as response:
            assert response.status == 200, path
            assert response.read(), path

    token_match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', signup)
    if token_match is None:
        raise AssertionError("Registration form is missing its CSRF token.")
    registration = urlencode({
        "name": "Executable Smoke Test",
        "email": "exe-smoke@example.test",
        "password": "SmokeTest-Pass-2026!",
        "csrf_token": token_match.group(1),
    }).encode("utf-8")
    with opener.open(Request(f"{base_url}/signup", data=registration), timeout=10) as response:
        assert response.status == 200
    with opener.open(f"{base_url}/api/auth/me", timeout=5) as response:
        payload = json.load(response)
        # API may put the user directly in the response or inside data.
        user = payload.get("user", payload.get("data", payload))
        assert user["email"] == "exe-smoke@example.test"


def stop_process(process: subprocess.Popen) -> None:
    if os.name == "nt":
        # A one-file PyInstaller process owns a child process; kill
        # the entire tree before deleting temporary SQLite files.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
    elif process.poll() is None:
        process.terminate()
    process.wait(timeout=15)


def verify_saved_account(base_url: str, process: subprocess.Popen, opener) -> None:
    wait_until_ready(base_url, process, opener)
    with opener.open(f"{base_url}/login", timeout=5) as response:
        login = response.read().decode("utf-8")
    token_match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', login)
    assert token_match is not None
    credentials = urlencode({
        "email": "exe-smoke@example.test",
        "password": "SmokeTest-Pass-2026!",
        "csrf_token": token_match.group(1),
    }).encode("utf-8")
    with opener.open(Request(f"{base_url}/login", data=credentials), timeout=10) as response:
        assert response.status == 200
    with opener.open(f"{base_url}/api/auth/me", timeout=5) as response:
        payload = json.load(response)
        user = payload.get("user", payload.get("data", payload))
        assert user["email"] == "exe-smoke@example.test", "Account must survive an executable restart."


def run_smoke_test(executable: Path) -> None:
    executable = executable.resolve(strict=True)
    if not executable.is_file():
        raise ValueError("The executable path must identify a file.")
    port = unused_port()
    base_url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="pricewise-exe-smoke-") as temporary:
        temporary_path = Path(temporary)
        environment = {
            **os.environ,
            "PRICEWISE_DATA_DIR": str(temporary_path / "data"),
            "PRICEWISE_MODE": "demo",
            "PRICEWISE_OPEN_BROWSER": "0",
            "PRICEWISE_PORT": str(port),
            "PRICEWISE_SCHEDULER_ENABLED": "0",
        }
        log_path = temporary_path / "executable.log"
        with log_path.open("w", encoding="utf-8") as output:
            process = subprocess.Popen(
                [str(executable), "--no-browser", "--port", str(port)],
                cwd=temporary, env=environment, stdout=output, stderr=subprocess.STDOUT,
            )
            try:
                opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
                verify_server(base_url, process, opener)
                databases = list((temporary_path / "data").glob("*.db")) + list(
                    (temporary_path / "data").glob("*.sqlite*")
                )
                assert databases, "Database must be stored in the writable data directory."
                stop_process(process)
                process = subprocess.Popen(
                    [str(executable), "--no-browser", "--port", str(port)],
                    cwd=temporary, env=environment, stdout=output, stderr=subprocess.STDOUT,
                )
                fresh_session = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
                verify_saved_account(base_url, process, fresh_session)
            except Exception:
                output.flush()
                print(log_path.read_text(encoding="utf-8"), flush=True)
                raise
            finally:
                stop_process(process)
    print("Packaged executable smoke test passed: health, templates, assets, registration, SQLite persistence.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    run_smoke_test(parser.parse_args().executable)
