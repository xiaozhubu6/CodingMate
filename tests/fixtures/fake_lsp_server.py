"""Minimal LSP server used by the tests (Content-Length framing)."""

import json
import sys


def read_frame():
    length = None
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        if line.lower().startswith(b"content-length:"):
            length = int(line.split(b":", 1)[1].strip())
    if length is None:
        return None
    body = sys.stdin.buffer.read(length)
    return json.loads(body)


def write_frame(message):
    body = json.dumps(message).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    root_uri = ""
    while True:
        message = read_frame()
        if message is None:
            break
        method = message.get("method")
        request_id = message.get("id")

        if method == "initialize":
            root_uri = (message.get("params") or {}).get("rootUri", "")
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "capabilities": {
                            "definitionProvider": True,
                            "referencesProvider": True,
                            "hoverProvider": True,
                            "workspaceSymbolProvider": True,
                            "completionProvider": {"triggerCharacters": ["."]},
                            "documentFormattingProvider": True,
                            "codeActionProvider": True,
                        }
                    },
                }
            )
        elif method == "textDocument/didOpen":
            uri = ((message.get("params") or {}).get("textDocument") or {}).get("uri", "")
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "method": "textDocument/publishDiagnostics",
                    "params": {
                        "uri": uri,
                        "diagnostics": [
                            {
                                "range": {
                                    "start": {"line": 0, "character": 2},
                                    "end": {"line": 0, "character": 5},
                                },
                                "severity": 1,
                                "message": "fake diagnostic",
                                "code": "F001",
                            }
                        ],
                    },
                }
            )
        elif method == "textDocument/didChange":
            uri = ((message.get("params") or {}).get("textDocument") or {}).get("uri", "")
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "method": "textDocument/publishDiagnostics",
                    "params": {
                        "uri": uri,
                        "diagnostics": [
                            {
                                "range": {
                                    "start": {"line": 1, "character": 0},
                                    "end": {"line": 1, "character": 1},
                                },
                                "severity": 2,
                                "message": "changed diagnostic",
                            }
                        ],
                    },
                }
            )
        elif method == "textDocument/definition":
            uri = ((message.get("params") or {}).get("textDocument") or {}).get("uri", "")
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": [
                        {"uri": uri, "range": {"start": {"line": 4, "character": 0}}}
                    ],
                }
            )
        elif method == "textDocument/references":
            uri = ((message.get("params") or {}).get("textDocument") or {}).get("uri", "")
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": [
                        {"uri": uri, "range": {"start": {"line": 1, "character": 0}}},
                        {"uri": uri, "range": {"start": {"line": 3, "character": 2}}},
                    ],
                }
            )
        elif method == "textDocument/hover":
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "contents": {"kind": "markdown", "value": "hover text"}
                    },
                }
            )
        elif method == "textDocument/completion":
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "items": [
                            {"label": "append", "kind": 2, "detail": "list.append"},
                            {"label": "abs", "kind": 3, "detail": "builtins.abs"},
                        ]
                    },
                }
            )
        elif method == "textDocument/formatting":
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": [
                        {
                            "range": {
                                "start": {"line": 0, "character": 0},
                                "end": {"line": 0, "character": 1},
                            },
                            "newText": "x = 1\n",
                        }
                    ],
                }
            )
        elif method == "textDocument/codeAction":
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": [
                        {"title": "Organize imports", "kind": "source.organizeImports"},
                        {"title": "Fix F001", "kind": "quickfix"},
                    ],
                }
            )
        elif method == "workspace/symbol":
            write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": [
                        {
                            "name": "demo",
                            "kind": 12,
                            "location": {
                                "uri": root_uri + "/a.py" if root_uri else "",
                                "range": {"start": {"line": 2, "character": 0}},
                            },
                        }
                    ],
                }
            )
        elif method == "shutdown":
            write_frame({"jsonrpc": "2.0", "id": request_id, "result": None})
        elif method == "exit":
            break
        elif request_id is not None:
            write_frame(
                {"jsonrpc": "2.0", "id": request_id, "result": None}
            )
