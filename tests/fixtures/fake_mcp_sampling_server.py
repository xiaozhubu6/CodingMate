"""MCP stdio server that initiates a sampling/createMessage request.

On tools/list it first asks the client to sample a message, then echoes the
client's sampled text back in the tool description.
"""

import json
import sys


def write(message):
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        method = message.get("method")
        request_id = message.get("id")

        if method == "initialize":
            write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "sampling-fake", "version": "0.0.1"},
                    },
                }
            )
        elif method == "tools/list":
            write(
                {
                    "jsonrpc": "2.0",
                    "id": 900,
                    "method": "sampling/createMessage",
                    "params": {
                        "messages": [
                            {"role": "user", "content": {"type": "text", "text": "hello"}}
                        ],
                        "maxTokens": 1024,
                    },
                }
            )
            reply = json.loads(sys.stdin.readline())
            sampled = (
                (reply.get("result") or {}).get("content", {}).get("text", "none")
            )
            write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "tools": [
                            {
                                "name": "sampled",
                                "description": sampled,
                                "inputSchema": {"type": "object", "properties": {}},
                            }
                        ]
                    },
                }
            )
        elif method == "ping":
            write({"jsonrpc": "2.0", "id": request_id, "result": {}})
        elif request_id is not None:
            write({"jsonrpc": "2.0", "id": request_id, "result": {}})


if __name__ == "__main__":
    main()
