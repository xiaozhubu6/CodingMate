"""Tests for native child-window browser endpoints and the window bridge.

The GUI itself never starts here: webview.guilib stays unset (endpoint must
report unsupported) or is monkeypatched with a fake create_window.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from codingagent.server import native_window
from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge

TOKEN = "secret-token"


class StubController:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.state: dict[str, Any] = {}


@pytest.fixture()
def client(tmp_path: Path):
    bridge = ServerBridge(StubController(tmp_path))
    app = create_app(bridge, TOKEN)
    with TestClient(app) as c:
        yield c


class FakeEvent:
    def __init__(self) -> None:
        self.handlers: list = []

    def __iadd__(self, fn):
        self.handlers.append(fn)
        return self


class FakeWindow:
    def __init__(self) -> None:
        self.events = type("Events", (), {"closed": FakeEvent()})()
        self.on_top = False
        self.focus_calls = 0

    def focus(self) -> None:
        self.focus_calls += 1


@pytest.fixture()
def fake_shell(monkeypatch):
    created: list[tuple[str, str]] = []
    win = FakeWindow()

    def fake_create_window(title, url, **kwargs):
        created.append((title, url))
        return win

    import webview

    monkeypatch.setattr(webview, "guilib", "cocoa", raising=False)
    monkeypatch.setattr(webview, "create_window", fake_create_window)
    native_window._windows.clear()
    yield created, win
    native_window._windows.clear()


def test_native_endpoint_reports_unsupported_without_shell(client) -> None:
    res = client.get("/api/browser/native", headers={"X-API-Token": TOKEN})
    assert res.status_code == 200
    assert res.json() == {"supported": False}


def test_open_requires_token(client) -> None:
    res = client.post("/api/browser/open", json={"url": "https://example.com"})
    assert res.status_code in (401, 403)


def test_open_rejects_non_http_url(client) -> None:
    res = client.post(
        "/api/browser/open",
        json={"url": "file:///etc/passwd"},
        headers={"X-API-Token": TOKEN},
    )
    assert res.status_code == 400
    assert "http" in res.json()["detail"]


def test_open_without_shell_returns_400(client) -> None:
    res = client.post(
        "/api/browser/open",
        json={"url": "https://example.com"},
        headers={"X-API-Token": TOKEN},
    )
    assert res.status_code == 400
    assert "桌面窗口模式" in res.json()["detail"]


def test_open_creates_native_window_under_shell(fake_shell) -> None:
    created, win = fake_shell
    result = native_window.open_external("https://example.com/")
    assert result == {"ok": True, "reused": False}
    assert created == [("CodeMate 浏览器 · https://example.com/", "https://example.com/")]
    assert native_window._windows["https://example.com/"] is win

    # Reopening the same URL focuses the existing window instead of duplicating.
    result = native_window.open_external("https://example.com/")
    assert result == {"ok": True, "reused": True}
    assert len(created) == 1

    # Closing drops it so a later open creates a fresh window.
    win.events.closed.handlers[0]()
    assert "https://example.com/" not in native_window._windows


def test_open_endpoint_under_fake_shell(client, fake_shell) -> None:
    created, _ = fake_shell
    res = client.post(
        "/api/browser/open",
        json={"url": "https://example.com/path"},
        headers={"X-API-Token": TOKEN},
    )
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert len(created) == 1


def test_validate_rejects_garbage() -> None:
    for bad in ("", "not a url", "ftp://example.com", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            native_window.open_external(bad)
