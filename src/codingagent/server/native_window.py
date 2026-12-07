"""Native child-window bridge for external sites in the built-in browser.

External pages cannot be iframed (X-Frame-Options/CSP) and a server-side text
fetch is not a real browser. When the UI runs inside a pywebview shell, the
external page is opened in a second native window (WKWebView / WebView2):
real rendering, JS, logins and downloads, with cookies persisted across
launches. Outside the shell (plain browser mode) opening is unsupported and
the frontend falls back to the system browser.

pywebview must be started on the main thread; create_window() called later
from a worker thread creates the window immediately (verified against 6.2.1).
"""

from __future__ import annotations

import threading
from typing import Any
from urllib.parse import urlparse

_window_lock = threading.Lock()
# Latest window per URL: reopening the same site focuses it instead of
# stacking duplicate windows.
_windows: dict[str, Any] = {}


def supported() -> bool:
    try:
        import webview  # noqa: F401
    except ImportError:
        return False
    import webview  # type: ignore[import-not-found]

    return bool(webview.guilib)


def _validate(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("仅支持 http/https 网址")
    return url.strip()


def open_external(url: str) -> dict[str, Any]:
    """Open an external page in a native child window. Called from a worker."""
    url = _validate(url)
    import webview  # type: ignore[import-not-found]

    if not webview.guilib:
        raise RuntimeError("当前不是桌面窗口模式，无法打开内置原生窗口")

    with _window_lock:
        existing = _windows.get(url)
        if existing is not None:
            try:
                existing.on_top = True
                existing.on_top = False
                return {"ok": True, "reused": True}
            except Exception:
                _windows.pop(url, None)

        window = webview.create_window(
            f"CodeMate 浏览器 · {url}",
            url,
            width=1200,
            height=820,
            min_size=(480, 360),
            text_select=True,
        )
        if window is not None:
            _windows[url] = window

            def _drop(*_args: Any) -> None:
                with _window_lock:
                    _windows.pop(url, None)

            window.events.closed += _drop
            return {"ok": True, "reused": False}
    # create_window refused the window (events.initialized cancelled it).
    raise RuntimeError("原生窗口创建被取消")
