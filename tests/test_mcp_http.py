from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from codingagent.engine.mcp_client import (
    HttpMcpServer,
    McpManager,
    McpServerConfig,
    parse_sse_payloads,
)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: Any) -> None:  # silence test output
        pass

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0"))
        message = json.loads(self.rfile.read(length) or b"{}")
        method = message.get("method")
        request_id = message.get("id")

        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                "serverInfo": {"name": "fake-http", "version": "0.0.1"},
            }
        elif method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "echo",
                        "description": "echo",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                        },
                        "annotations": {"readOnlyHint": True},
                    }
                ]
            }
        elif method == "tools/call":
            text = ((message.get("params") or {}).get("arguments") or {}).get("text", "")
            result = {"content": [{"type": "text", "text": f"echo:{text}"}]}
        elif method == "resources/list":
            result = {"resources": [{"uri": "file:///a.txt", "name": "a"}]}
        elif method == "prompts/list":
            result = {"prompts": [{"name": "review", "description": "review code"}]}
        else:
            result = {}

        if request_id is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        body = json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if method == "initialize":
            self.send_header("Mcp-Session-Id", "test-session")
        self.end_headers()
        self.wfile.write(body)


def serve() -> tuple[HTTPServer, str]:
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    return server, f"http://{host}:{port}/mcp"


def test_http_server_lists_and_calls_tools() -> None:
    server, url = serve()
    try:
        client = HttpMcpServer(McpServerConfig(name="http", url=url, timeout=10))
        client.start()
        assert client.session_id == "test-session"
        tools = client.list_tools()
        assert tools[0]["name"] == "echo"
        text, is_error = client.call_tool("echo", {"text": "hi"})
        assert text == "echo:hi"
        assert not is_error
        client.close()
    finally:
        server.shutdown()


def test_http_manager_resources_and_prompts() -> None:
    server, url = serve()
    try:
        manager = McpManager([McpServerConfig(name="http", url=url, timeout=10)])
        manager.start()
        from codingagent.tools.mcp_adapter import McpToolAdapter

        adapters = [
            McpToolAdapter(manager, server, definition)
            for server, definition in manager.tool_definitions()
        ]
        assert adapters[0].name == "mcp__http__echo"

        resources = manager.request_json("resources/list", {})
        prompts = manager.request_json("prompts/list", {})
        assert "file:///a.txt" in resources
        assert "review" in prompts
        manager.close()
    finally:
        server.shutdown()


def test_parse_sse_payloads() -> None:
    body = (
        'event: message\n'
        'data: {"jsonrpc":"2.0","id":1}\n'
        "\n"
        'data: {"jsonrpc":"2.0","id":2,"result":{"ok":true}}\n'
        "\n"
    )
    events = parse_sse_payloads(body)
    assert [event.get("id") for event in events] == [1, 2]
