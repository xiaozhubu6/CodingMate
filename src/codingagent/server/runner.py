"""Process entry: start the local server and open the UI shell."""

from __future__ import annotations

import secrets
import socket
import sys
import threading
import time
import webbrowser
from typing import Any

from codingagent.app.paths import webview_storage_dir
from codingagent.app.settings import Settings
from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge


# Persistent WebView storage so logins in native browser windows survive
# restarts. macOS cocoa ignores storage_path (uses the system default store
# when not in private mode); Windows WebView2 uses this folder directly.
def _webview_storage() -> str:
    return str(webview_storage_dir())


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start(settings: Settings) -> tuple[Any, ServerBridge, Any, str, str]:
    """Build controller + server without blocking (tests and embedding)."""
    import uvicorn

    from codingagent.app.controller import AgentController

    controller = AgentController(settings)
    token = secrets.token_urlsafe(24)
    port = _free_port()
    bridge = ServerBridge(controller)
    app = create_app(bridge, token)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        timeout_graceful_shutdown=1,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    server._serve_thread = thread  # type: ignore[attr-defined]
    # Wait for the socket (bounded; fail loudly instead of opening a dead URL).
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.02)
    else:
        raise RuntimeError("本地服务启动超时")
    base_url = f"http://127.0.0.1:{port}"
    return controller, bridge, server, base_url, token


def _open_window(url: str) -> bool:
    """Prefer a native pywebview window; return False when unavailable."""
    try:
        import webview  # type: ignore[import-not-found]
    except ImportError:
        return False
    # WKWebView cancels blob/attachment downloads unless explicitly allowed;
    # session export relies on the native save panel this unlocks.
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.create_window(
        "CodingMate",
        url,
        width=1440,
        height=900,
        min_size=(1024, 700),
        # pywebview 默认禁止选中文本（text_select=False），会让聊天内容
        # 无法复制；终端风界面仍必须支持选中复制。
        text_select=True,
    )
    # private_mode=False keeps cookies/localStorage: without it the cocoa
    # backend wipes the default data store on every window, including child
    # browser windows, so logins would not persist.
    webview.start(private_mode=False, storage_path=_webview_storage())
    return True


def run(settings: Settings, mode: str = "browser") -> None:
    """Blocking entry used by the CLI. mode: browser | window."""
    controller, bridge, server, base_url, token = start(settings)
    url = f"{base_url}/?token={token}"
    try:
        if mode == "window" and _open_window(url):
            return  # window closed -> process exits
        print(f"CodingMate 已启动：{url}", flush=True)
        webbrowser.open(url)
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        _shutdown_runtime(controller, bridge, server)


def _shutdown_runtime(controller: Any, bridge: ServerBridge, server: Any) -> None:
    from codingagent.server.api import shutdown_sse_executor

    started = time.monotonic()
    try:
        bridge.close_streams()
    except Exception:  # noqa: BLE001 - 退出清理继续往下走
        pass
    server.should_exit = True
    if hasattr(server, "force_exit"):
        server.force_exit = True
    serve_thread = getattr(server, "_serve_thread", None)
    if serve_thread is not None:
        serve_thread.join(timeout=1.0)
    controller.shutdown()
    shutdown_sse_executor()
    elapsed = time.monotonic() - started
    if elapsed >= 1.0:
        print(f"CodingMate 退出清理用时 {elapsed:.1f}s", file=sys.stderr, flush=True)
