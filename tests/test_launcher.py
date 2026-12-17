"""Launcher checks run without opening a browser or starting a real server."""

from io import BytesIO
import json
from types import SimpleNamespace
from urllib.error import URLError

import pytest

import launcher


class HealthResponse(BytesIO):
    status = 200


@pytest.mark.parametrize("value", ["0", "65536", "-1", "abc", "1.5"])
def test_launcher_rejects_invalid_ports_before_startup(value):
    with pytest.raises(SystemExit):
        launcher.parse_arguments(["--port", value])


def test_browser_waits_for_healthy_server(monkeypatch):
    attempts = iter([URLError("starting"), {"status": "starting"}, {"status": "ok"}])
    opened = []

    def response(*args, **kwargs):
        result = next(attempts)
        if isinstance(result, Exception):
            raise result
        return HealthResponse(json.dumps(result).encode())

    monkeypatch.setattr(launcher, "urlopen", response)
    monkeypatch.setattr(launcher.time, "sleep", lambda _: None)
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url, new: opened.append(url) or True)
    assert launcher.open_browser_when_ready("http://127.0.0.1:5010")
    assert opened == ["http://127.0.0.1:5010"]


def test_browser_not_opened_on_startup_timeout(monkeypatch):
    opened = []
    monkeypatch.setattr(launcher.webbrowser, "open", lambda *a, **k: opened.append(a))
    assert not launcher.open_browser_when_ready("http://127.0.0.1:5010", timeout=0)
    assert opened == []


def test_browser_disabled_and_server_bound_to_loopback(monkeypatch):
    events = []
    app = SimpleNamespace(extensions={})
    server = SimpleNamespace(
        run=lambda: events.append("run"), close=lambda: events.append("close"),
    )

    def make_server(application, **options):
        assert application is app
        assert options["host"] == "127.0.0.1"
        assert options["port"] == 5010
        return server

    monkeypatch.setattr(launcher, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setattr(launcher, "create_app", lambda: app)
    monkeypatch.setattr(launcher, "create_server", make_server)
    monkeypatch.setattr(launcher, "Thread", lambda **kwargs: pytest.fail("Browser must remain closed"))
    monkeypatch.setenv("PRICEWISE_OPEN_BROWSER", "0")
    monkeypatch.setenv("PRICEWISE_PORT", "5000")
    assert launcher.main(["--port", "5010"]) == 0
    assert events == ["run", "close"]


def test_port_conflict_does_not_open_browser(monkeypatch):
    monkeypatch.setattr(launcher, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setattr(launcher, "create_app", lambda: SimpleNamespace(extensions={}))

    def fail_bind(*args, **kwargs):
        raise OSError("address in use")

    monkeypatch.setattr(launcher, "create_server", fail_bind)
    monkeypatch.setattr(launcher, "Thread", lambda **kwargs: pytest.fail("Do not open conflicting server"))
    monkeypatch.setenv("PRICEWISE_PORT", "5000")
    assert launcher.main([]) == 1
