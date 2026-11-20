"""Minimal MCP stdio server used by the tests."""

import json
import sys


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = message.get("method")
        request_id = message.get("id")

        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "fake", "version": "0.0.1"},
            }
        elif method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "echo",
                        "description": "Echo the given text",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                            "required": ["text"],
                        },
                        "annotations": {"readOnlyHint": True},
                    }
                ]
            }
        elif method == "tools/call":
            params = message.get("params") or {}
            text = (params.get("arguments") or {}).get("text", "")
            result = {
                "content": [{"type": "text", "text": f"echo:{text}"}],
                "isError": False,
            }
        elif request_id is None:
            continue
        else:
            result = {}

        if request_id is not None:
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}) + "\n"
            )
            sys.stdout.flush()


if __name__ == "__main__":
    main()
