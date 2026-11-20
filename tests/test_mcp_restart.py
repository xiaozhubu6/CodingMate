from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any


class CountingHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    initialize_count = 0

    def log_message(self, *args: Any) -> None:
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        message = json.loads(self.rfile.read(length) or b"{}")
        method = message.get("method")
        request_id = message.get("id")

        if method == "initialize":
            CountingHandler.initialize_count += 1
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "counting", "version": "0"},
            }
        elif method == "tools/list":
            result = {"tools": []}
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
        self.end_headers()
        self.wfile.write(body)


def test_settings_change_does_not_restart_mcp(tmp_path: Path) -> None:
    from codingagent.app.controller import AgentController
    from codingagent.app.settings import Settings

    server = HTTPServer(("127.0.0.1", 0), CountingHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address
    (tmp_path / ".codingagent").mkdir()
    (tmp_path / ".codingagent" / "mcp.json").write_text(
        json.dumps(
            {
                "servers": {
                    "counting": {
                        "url": f"http://{host}:{port}/mcp",
                        "timeout": 10,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    CountingHandler.initialize_count = 0
    settings = Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    controller = AgentController(settings)
    try:
        assert CountingHandler.initialize_count == 1

        settings.effort = "low"
        controller.apply_settings(settings)

        assert CountingHandler.initialize_count == 1
    finally:
        controller.shutdown()
        server.shutdown()
