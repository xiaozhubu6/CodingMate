from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from codingagent.engine.mcp_client import (
    McpManager,
    McpServer,
    McpServerConfig,
    load_mcp_config,
    validate_server_config,
)
from codingagent.tools.base import ToolContext
from codingagent.tools.mcp_resources import McpAuthTool

FIXTURE = Path(__file__).parent / "fixtures" / "fake_mcp_server.py"
SAMPLING_FIXTURE = Path(__file__).parent / "fixtures" / "fake_mcp_sampling_server.py"


def stdio_config(name: str = "fake", fixture: Path = FIXTURE) -> McpServerConfig:
    return McpServerConfig(
        name=name,
        command=sys.executable,
        args=[str(fixture)],
        timeout=20,
    )


# -- config validation ------------------------------------------------------


def test_validate_rejects_bad_name_and_timeout() -> None:
    _, problems = validate_server_config("bad name!", {"command": "x"})
    assert problems and "服务器名" in problems[0]

    _, problems = validate_server_config("ok", {"command": "x", "timeout": 99999})
    assert problems and "timeout" in problems[0]


def test_validate_http_requires_url_scheme() -> None:
    config, problems = validate_server_config("web", {"url": "ftp://x"})
    assert config is None
    assert problems

    config, problems = validate_server_config(
        "web", {"url": "https://x/mcp", "headers": {"X-Token": "abc"}}
    )
    assert not problems
    assert config is not None and config.headers == {"X-Token": "abc"}


def test_load_config_keeps_valid_and_reports_bad(tmp_path: Path) -> None:
    (tmp_path / ".codingagent").mkdir()
    (tmp_path / ".codingagent" / "mcp.json").write_text(
        json.dumps(
            {
                "servers": {
                    "good": {"command": sys.executable, "args": [str(FIXTURE)]},
                    "broken": {"timeout": 0},
                }
            }
        ),
        encoding="utf-8",
    )

    servers, problems = load_mcp_config(tmp_path)

    assert [server.name for server in servers] == ["good"]
    assert any("broken" in problem for problem in problems)


# -- lifecycle --------------------------------------------------------------


def test_healthcheck_reports_healthy() -> None:
    manager = McpManager([stdio_config()])
    try:
        manager.start()
        report = manager.healthcheck()
        assert report["fake"]["status"] == "healthy"
    finally:
        manager.close()


def test_restart_reconnects_server() -> None:
    manager = McpManager([stdio_config()])
    try:
        manager.start()
        report = manager.restart("fake")
        assert report["status"] == "healthy"
        assert manager.servers["fake"].health()["status"] == "healthy"
    finally:
        manager.close()


def test_restart_unknown_server_is_error() -> None:
    manager = McpManager([])
    assert manager.restart("ghost")["status"] == "error"


def _hang_ignoring_sigterm() -> subprocess.Popen[str]:
    proc = subprocess.Popen(
        ["/bin/sh", "-c", 'trap "" TERM; echo ready; sleep 30'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    assert proc.stdout.readline().strip() == "ready"
    return proc


def test_mcp_close_kills_hung_process_quickly() -> None:
    server = McpServer(stdio_config("hung"))
    server.process = _hang_ignoring_sigterm()
    started = time.monotonic()
    server.close()
    elapsed = time.monotonic() - started
    assert elapsed < 2.0
    assert server.process is None


def test_mcp_manager_close_does_not_serialize_hung_waits() -> None:
    manager = McpManager([stdio_config("a"), stdio_config("b")])
    first = McpServer(stdio_config("a"))
    second = McpServer(stdio_config("b"))
    first.process = _hang_ignoring_sigterm()
    second.process = _hang_ignoring_sigterm()
    manager.servers = {"a": first, "b": second}
    started = time.monotonic()
    manager.close()
    elapsed = time.monotonic() - started
    assert elapsed < 2.5


def test_startup_is_degraded_per_server() -> None:
    manager = McpManager(
        [
            stdio_config(),
            McpServerConfig(name="broken", command="/nonexistent/binary-xyz"),
        ]
    )
    try:
        manager.start()
        assert "fake" in manager.servers
        assert "broken" not in manager.servers
        assert any("broken" in error for error in manager.errors)
    finally:
        manager.close()


# -- sampling ---------------------------------------------------------------


def test_sampling_request_is_answered_by_handler() -> None:
    manager = McpManager(
        [stdio_config("sampler", SAMPLING_FIXTURE)]
    )
    manager.sampling_handler = lambda params: {
        "role": "assistant",
        "content": {"type": "text", "text": "SAMPLED_TEXT"},
        "model": "test",
        "stopReason": "endTurn",
    }
    try:
        manager.start()
        definitions = manager.tool_definitions()
        assert definitions
        assert definitions[0][1]["description"] == "SAMPLED_TEXT"
    finally:
        manager.close()


def test_sampling_without_handler_returns_method_error() -> None:
    server = McpServer(stdio_config("sampler", SAMPLING_FIXTURE))
    try:
        server.start()
        tools = server.list_tools()
        # The fixture falls back to "none" when the client answers with an error.
        assert tools[0]["description"] == "none"
    finally:
        server.close()


# -- McpAuth tool -----------------------------------------------------------


def test_mcpauth_healthcheck_without_token() -> None:
    manager = McpManager([stdio_config()])
    manager.start()
    ctx = ToolContext(workspace=Path("."), state={"mcp": manager})
    try:
        result = McpAuthTool().execute({"server": "fake"}, ctx)
        assert not result.is_error
        assert "healthy" in result.output
    finally:
        manager.close()


def test_mcpauth_token_rejected_for_stdio() -> None:
    manager = McpManager([stdio_config()])
    manager.start()
    ctx = ToolContext(workspace=Path("."), state={"mcp": manager})
    try:
        result = McpAuthTool().execute(
            {"server": "fake", "token": "t"}, ctx
        )
        assert result.is_error
    finally:
        manager.close()


class _AuthHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: Any) -> None:
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        message = json.loads(self.rfile.read(length) or b"{}")
        if (
            message.get("id") is not None
            and message.get("method") != "initialize"
            and self.headers.get("Authorization") != "Bearer secret"
        ):
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps(
            {"jsonrpc": "2.0", "id": message.get("id"), "result": {}}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_mcpauth_attaches_http_token() -> None:
    httpd = HTTPServer(("127.0.0.1", 0), _AuthHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    host, port = httpd.server_address
    url = f"http://{host}:{port}/mcp"
    manager = McpManager([McpServerConfig(name="web", url=url, timeout=10)])
    manager.start()
    ctx = ToolContext(workspace=Path("."), state={"mcp": manager})
    try:
        # Before the token: ping is unauthorized.
        assert manager.healthcheck()["web"]["status"] == "auth_required"
        result = McpAuthTool().execute(
            {"server": "web", "token": "secret"}, ctx
        )
        assert not result.is_error, result.output
        assert manager.healthcheck()["web"]["status"] == "healthy"
    finally:
        manager.close()
        httpd.shutdown()
