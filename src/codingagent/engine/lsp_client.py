"""Minimal LSP client over stdio (Content-Length framing).

Supports the queries a coding agent actually needs: diagnostics, definition,
references, hover and workspace symbols. Servers are started lazily by file
extension.
"""

from __future__ import annotations

import hashlib
import json
import queue
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse


class LspError(RuntimeError):
    pass


@dataclass
class LspServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    extensions: list[str] = field(default_factory=list)
    timeout: int = 20


def load_lsp_config(workspace: Path) -> tuple[list[LspServerConfig], list[str]]:
    servers: dict[str, LspServerConfig] = {}
    problems: list[str] = []
    for path in (
        Path.home() / ".codingagent" / "lsp.json",
        workspace / ".codingagent" / "lsp.json",
    ):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"{path}: {exc}")
            continue
        raw_servers = data.get("servers") if isinstance(data, dict) else None
        if not isinstance(raw_servers, dict):
            problems.append(f"{path}: 缺少 servers 对象")
            continue
        for name, raw in raw_servers.items():
            if not isinstance(raw, dict) or not raw.get("command"):
                problems.append(f"{path}:{name}: 缺少 command")
                continue
            servers[name] = LspServerConfig(
                name=name,
                command=str(raw["command"]),
                args=[str(a) for a in raw.get("args") or []],
                extensions=[
                    str(ext) for ext in raw.get("extensions") or []
                ],
                timeout=int(raw.get("timeout") or 20),
            )
    return list(servers.values()), problems


LANGUAGE_IDS = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescriptreact",
    ".js": "javascript",
    ".jsx": "javascriptreact",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
}


def _path_to_uri(path: Path) -> str:
    return path.resolve().as_uri()


def _uri_to_path(uri: str) -> Path:
    parsed = urlparse(uri)
    return Path(unquote(parsed.path))


def _read_frame(stream: Any) -> dict[str, Any] | None:
    length = None
    while True:
        line = stream.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        lowered = line.lower()
        if lowered.startswith(b"content-length:"):
            try:
                length = int(line.split(b":", 1)[1].strip())
            except ValueError:
                return None
    if length is None:
        return None
    body = stream.read(length)
    if not body:
        return None
    try:
        message = json.loads(body)
    except json.JSONDecodeError:
        return None
    return message if isinstance(message, dict) else None


class LspClient:
    def __init__(self, config: LspServerConfig, root: Path):
        self.config = config
        self.root = root
        self.process: subprocess.Popen | None = None
        self._responses: queue.Queue[dict[str, Any]] = queue.Queue()
        self._diagnostics: dict[str, list[dict[str, Any]]] = {}
        self._next_id = 0
        self._write_lock = threading.Lock()
        self._opened: set[str] = set()
        self._hashes: dict[str, str] = {}
        self._versions: dict[str, int] = {}

    def start(self) -> None:
        try:
            self.process = subprocess.Popen(
                [self.config.command, *self.config.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise LspError(f"无法启动 LSP 服务器 {self.config.name}：{exc}") from exc
        threading.Thread(target=self._read_loop, daemon=True).start()
        self.request(
            "initialize",
            {
                "processId": None,
                "rootUri": _path_to_uri(self.root),
                "capabilities": {
                    "textDocument": {
                        "definition": {"linkSupport": True},
                        "references": {},
                        "hover": {"contentFormat": ["markdown", "plaintext"]},
                        "publishDiagnostics": {},
                        "completion": {"completionItem": {"snippetSupport": False}},
                        "formatting": {},
                        "codeAction": {"codeActionLiteralSupport": {}},
                    },
                    "workspace": {"symbol": {}},
                },
            },
        )
        self.notify("initialized", {})

    def _read_loop(self) -> None:
        assert self.process is not None and self.process.stdout is not None
        while True:
            message = _read_frame(self.process.stdout)
            if message is None:
                return
            if "id" in message:
                self._responses.put(message)
            elif message.get("method") == "textDocument/publishDiagnostics":
                params = message.get("params") or {}
                uri = str(params.get("uri", ""))
                self._diagnostics[uri] = params.get("diagnostics") or []

    def _write(self, message: dict[str, Any]) -> None:
        assert self.process is not None and self.process.stdin is not None
        body = json.dumps(message, ensure_ascii=False).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        with self._write_lock:
            self.process.stdin.write(header + body)
            self.process.stdin.flush()

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def request(
        self, method: str, params: dict[str, Any], timeout: int | None = None
    ) -> Any:
        if self.process is None or self.process.poll() is not None:
            raise LspError(f"LSP 服务器 {self.config.name} 已退出")
        self._next_id += 1
        request_id = self._next_id
        self._write(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        )
        deadline = time.monotonic() + (timeout or self.config.timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LspError(f"{self.config.name} 在 {method} 上超时")
            try:
                message = self._responses.get(timeout=remaining)
            except queue.Empty as exc:
                raise LspError(f"{self.config.name} 在 {method} 上超时") from exc
            if message.get("id") != request_id:
                continue
            if "error" in message:
                error = message["error"]
                raise LspError(
                    f"{self.config.name}: "
                    + (str(error.get("message")) if isinstance(error, dict) else str(error))
                )
            return message.get("result")

    def did_open(self, path: Path) -> str:
        """Open on first use, afterwards sync changed content via didChange."""
        uri = _path_to_uri(path)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise LspError(f"读取文件失败：{exc}") from exc
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()

        if uri in self._opened:
            if self._hashes.get(uri) != digest:
                version = self._versions.get(uri, 1) + 1
                self._versions[uri] = version
                self._hashes[uri] = digest
                self.notify(
                    "textDocument/didChange",
                    {
                        "textDocument": {"uri": uri, "version": version},
                        "contentChanges": [{"text": text}],
                    },
                )
            return uri

        self.notify(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": uri,
                    "languageId": LANGUAGE_IDS.get(path.suffix.lower(), "plaintext"),
                    "version": 1,
                    "text": text,
                }
            },
        )
        self._opened.add(uri)
        self._hashes[uri] = digest
        self._versions[uri] = 1
        return uri

    def diagnostics(self, path: Path, wait: float = 2.0) -> list[dict[str, Any]]:
        uri = _path_to_uri(path)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
        if self._hashes.get(uri) not in (None, digest):
            # Drop stale diagnostics so the wait below sees the new publish.
            self._diagnostics.pop(uri, None)
        uri = self.did_open(path)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if uri in self._diagnostics:
                return self._diagnostics[uri]
            time.sleep(0.02)
        return []

    def position(self, path: Path, line: int, character: int) -> dict[str, Any]:
        uri = self.did_open(path)
        return {
            "textDocument": {"uri": uri},
            "position": {"line": line, "character": character},
        }

    def completion(self, path: Path, line: int, character: int) -> list[dict[str, Any]]:
        result = self.request(
            "textDocument/completion", self.position(path, line, character)
        )
        if isinstance(result, dict):  # CompletionList vs CompletionItem[]
            result = result.get("items") or []
        return result if isinstance(result, list) else []

    def formatting(self, path: Path) -> list[dict[str, Any]]:
        uri = self.did_open(path)
        result = self.request(
            "textDocument/formatting",
            {"textDocument": {"uri": uri}, "options": {"tabSize": 4, "insertSpaces": True}},
        )
        return result if isinstance(result, list) else []

    def code_actions(self, path: Path, line: int, character: int) -> list[dict[str, Any]]:
        uri = self.did_open(path)
        result = self.request(
            "textDocument/codeAction",
            {
                "textDocument": {"uri": uri},
                "range": {
                    "start": {"line": line, "character": character},
                    "end": {"line": line, "character": character},
                },
                "context": {"diagnostics": self._diagnostics.get(uri, [])},
            },
        )
        return result if isinstance(result, list) else []

    def close(self) -> None:
        if self.process is None:
            return
        try:
            self.process.terminate()
            self.process.wait(timeout=0.3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                self.process.kill()
                self.process.wait(timeout=0.3)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.process = None


class LspManager:
    def __init__(self, configs: list[LspServerConfig], root: Path):
        self.configs = configs
        self.root = root
        self.clients: dict[str, LspClient] = {}
        self.errors: list[str] = []

    def config_for(self, path: Path) -> LspServerConfig | None:
        suffix = path.suffix.lower()
        for config in self.configs:
            if suffix in {ext.lower() for ext in config.extensions}:
                return config
        return None

    def client_for(self, path: Path) -> LspClient:
        config = self.config_for(path)
        if config is None:
            raise LspError(
                f"没有为 {path.suffix} 配置 LSP 服务器。请写 {self.root}/.codingagent/lsp.json"
            )
        client = self.clients.get(config.name)
        if client is not None and (
            client.process is None or client.process.poll() is not None
        ):
            client.close()
            self.clients.pop(config.name, None)
            client = None
        if client is None:
            client = LspClient(config, self.root)
            client.start()
            self.clients[config.name] = client
        return client

    def any_client(self) -> LspClient:
        if self.clients:
            return next(iter(self.clients.values()))
        if not self.configs:
            raise LspError("没有配置任何 LSP 服务器")
        config = self.configs[0]
        client = LspClient(config, self.root)
        client.start()
        self.clients[config.name] = client
        return client

    def close(self) -> None:
        clients = list(self.clients.values())
        self.clients.clear()
        workers = [
            threading.Thread(target=client.close, daemon=True) for client in clients
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=1.0)
