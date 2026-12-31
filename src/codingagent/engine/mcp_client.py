"""MCP client (stdio and streamable HTTP transports)."""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from codingagent.app.paths import mcp_config_path

PROTOCOL_VERSION = "2024-11-05"
CLIENT_INFO = {"name": "codingagent", "version": "0.1.0"}


class McpError(RuntimeError):
    pass


@dataclass
class McpServerConfig:
    name: str
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str = ""
    timeout: int = 30
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)


def validate_server_config(name: str, raw: dict[str, Any]) -> tuple[McpServerConfig | None, list[str]]:
    """Validate one server entry. Returns (config, problems)."""
    problems: list[str] = []
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name):
        problems.append(f"{name}: 服务器名只能含字母数字、点、下划线、连字符")
    timeout = int(raw.get("timeout") or 30)
    if not 1 <= timeout <= 600:
        problems.append(f"{name}: timeout 必须在 1-600 秒之间")
    headers = {
        str(k): str(v)
        for k, v in (raw.get("headers") or {}).items()
        if isinstance(k, str)
    }

    if raw.get("url"):
        url = str(raw["url"])
        if not urlparse(url).scheme in ("http", "https"):
            problems.append(f"{name}: url 必须是 http(s) 地址")
            return None, problems
        return McpServerConfig(name=name, url=url, timeout=timeout, headers=headers), problems

    command = raw.get("command")
    if not command:
        problems.append(f"{name}: 缺少 command")
        return None, problems
    args = raw.get("args") or []
    if not isinstance(args, list):
        problems.append(f"{name}: args 必须是数组")
        args = []
    return (
        McpServerConfig(
            name=name,
            command=str(command),
            args=[str(a) for a in args],
            env={str(k): str(v) for k, v in (raw.get("env") or {}).items()},
            cwd=str(raw.get("cwd") or ""),
            timeout=timeout,
            headers=headers,
        ),
        problems,
    )


def load_mcp_config(workspace: Path) -> tuple[list[McpServerConfig], list[str]]:
    """Merge global and project configs. Returns (servers, problems)."""
    servers: dict[str, McpServerConfig] = {}
    problems: list[str] = []
    for path in (
        mcp_config_path(),
        workspace / ".codingagent" / "mcp.json",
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
            if not isinstance(raw, dict):
                problems.append(f"{path}:{name}: 配置必须是对象")
                continue
            config, config_problems = validate_server_config(str(name), raw)
            problems.extend(f"{path}:{p}" for p in config_problems)
            if config is not None:
                servers[config.name] = config
    return list(servers.values()), problems


class McpServer:
    def __init__(self, config: McpServerConfig):
        self.config = config
        self.process: subprocess.Popen | None = None
        self._responses: queue.Queue[dict[str, Any]] = queue.Queue()
        self._incoming: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stderr: list[str] = []
        self._next_id = 0
        self._lock = threading.Lock()
        self.capabilities: dict[str, Any] = {}
        # Called when the server sends sampling/createMessage; params -> result dict.
        self.sampling_handler: Any = None

    def start(self) -> None:
        env = os.environ.copy()
        env.update(self.config.env)
        try:
            self.process = subprocess.Popen(
                [self.config.command, *self.config.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                env=env,
                cwd=self.config.cwd or None,
            )
        except OSError as exc:
            raise McpError(f"无法启动 {self.config.name}：{exc}") from exc
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        threading.Thread(target=self._serve_incoming, daemon=True).start()
        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"sampling": {}} if self.sampling_handler else {},
                "clientInfo": CLIENT_INFO,
            },
        )
        self.capabilities = result.get("capabilities") or {}
        self.notify("notifications/initialized", {})

    def _read_stdout(self) -> None:
        assert self.process is not None and self.process.stdout is not None
        for line in self.process.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict) or "id" not in message:
                continue
            # A message carrying both id and method is a server->client request.
            if "method" in message:
                self._incoming.put(message)
            else:
                self._responses.put(message)

    def _serve_incoming(self) -> None:
        while True:
            try:
                message = self._incoming.get(timeout=1)
            except queue.Empty:
                if self.process is None or self.process.poll() is not None:
                    return
                continue
            reply: dict[str, Any] = {"jsonrpc": "2.0", "id": message.get("id")}
            method = message.get("method", "")
            if method == "sampling/createMessage" and self.sampling_handler is not None:
                try:
                    reply["result"] = self.sampling_handler(message.get("params") or {})
                except McpError as exc:
                    reply["error"] = {"code": -32603, "message": str(exc)}
            else:
                reply["error"] = {"code": -32601, "message": f"客户端不支持 {method}"}
            try:
                self._write(reply)
            except McpError:
                return

    def health(self) -> dict[str, Any]:
        if self.process is None or self.process.poll() is not None:
            return {"status": "down", "detail": "进程已退出"}
        try:
            self.request("ping", {}, timeout=5)
        except McpError as exc:
            return {"status": "unhealthy", "detail": str(exc)}
        return {"status": "healthy", "detail": "ping 正常"}

    def _read_stderr(self) -> None:
        assert self.process is not None and self.process.stderr is not None
        for line in self.process.stderr:
            self._stderr.append(line.rstrip())
            if len(self._stderr) > 100:
                del self._stderr[:50]

    def _write(self, message: dict[str, Any]) -> None:
        if self.process is None or self.process.stdin is None:
            raise McpError("MCP 服务器未启动")
        self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def request(
        self, method: str, params: dict[str, Any], timeout: int | None = None
    ) -> dict[str, Any]:
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            self._write(
                {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
            )
            deadline = time.monotonic() + (timeout or self.config.timeout)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise McpError(f"{self.config.name} 在 {method} 上超时")
                try:
                    message = self._responses.get(timeout=remaining)
                except queue.Empty as exc:
                    raise McpError(f"{self.config.name} 在 {method} 上超时") from exc
                if message.get("id") != request_id:
                    continue
                if "error" in message:
                    error = message["error"]
                    raise McpError(
                        f"{self.config.name}: {error.get('message', error)}"
                        if isinstance(error, dict)
                        else f"{self.config.name}: {error}"
                    )
                result = message.get("result")
                return result if isinstance(result, dict) else {}

    def list_tools(self) -> list[dict[str, Any]]:
        result = self.request("tools/list", {})
        tools = result.get("tools")
        return tools if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        result = self.request(
            "tools/call", {"name": name, "arguments": arguments}, timeout=120
        )
        return _content_text(result), bool(result.get("isError"))

    def close(self) -> None:
        if self.process is None:
            return
        try:
            self.process.stdin and self.process.stdin.close()
            self.process.terminate()
            self.process.wait(timeout=0.3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                self.process.kill()
                self.process.wait(timeout=0.3)
            except (OSError, subprocess.TimeoutExpired):
                pass
        finally:
            self.process = None


def _content_text(result: dict[str, Any]) -> str:
    parts: list[str] = []
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
        elif isinstance(block, dict):
            parts.append(json.dumps(block, ensure_ascii=False))
    return "\n".join(parts) or json.dumps(result, ensure_ascii=False)


def parse_sse_payloads(body: str) -> list[dict[str, Any]]:
    """Collect JSON payloads from an SSE body."""
    events: list[dict[str, Any]] = []
    data: list[str] = []
    for line in body.splitlines() + [""]:
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line and data:
            try:
                parsed = json.loads("\n".join(data))
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                events.append(parsed)
            data = []
    return events


class HttpMcpServer:
    """Streamable HTTP MCP transport (JSON or SSE responses)."""

    def __init__(self, config: McpServerConfig):
        self.config = config
        self.session_id = ""
        host = urlparse(config.url).hostname or ""
        # Local servers must not be routed through an HTTP proxy.
        local = host in ("localhost", "127.0.0.1", "::1")
        self.client = httpx.Client(timeout=config.timeout, trust_env=not local)
        self._next_id = 0
        self.capabilities: dict[str, Any] = {}
        self.auth_headers = dict(config.headers)

    def start(self) -> None:
        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": CLIENT_INFO,
            },
        )
        self.capabilities = result.get("capabilities") or {}
        self.notify("notifications/initialized", {})

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        headers.update(self.auth_headers)
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def _post(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            response = self.client.post(
                self.config.url, json=payload, headers=self._headers()
            )
        except httpx.HTTPError as exc:
            raise McpError(f"{self.config.name} HTTP 请求失败：{exc}") from exc
        session = response.headers.get("Mcp-Session-Id")
        if session:
            self.session_id = session
        if response.status_code >= 400:
            raise McpError(
                f"{self.config.name} 返回 {response.status_code}："
                f"{response.text[:500]}"
            )
        if not response.content.strip():
            return []
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            return parse_sse_payloads(response.text)
        try:
            message = response.json()
        except ValueError as exc:
            raise McpError(f"{self.config.name} 返回了无法解析的响应") from exc
        return [message] if isinstance(message, dict) else []

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._post({"jsonrpc": "2.0", "method": method, "params": params})

    def request(
        self, method: str, params: dict[str, Any], timeout: int | None = None
    ) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        messages = self._post(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        )
        for message in messages:
            if message.get("id") != request_id:
                continue
            if "error" in message:
                error = message["error"]
                raise McpError(
                    f"{self.config.name}: "
                    + (
                        str(error.get("message"))
                        if isinstance(error, dict)
                        else str(error)
                    )
                )
            result = message.get("result")
            return result if isinstance(result, dict) else {}
        raise McpError(f"{self.config.name} 没有返回 {method} 的结果")

    def list_tools(self) -> list[dict[str, Any]]:
        result = self.request("tools/list", {})
        tools = result.get("tools")
        return tools if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        return _content_text(result), bool(result.get("isError"))

    def health(self) -> dict[str, Any]:
        try:
            self.request("ping", {}, timeout=5)
        except McpError as exc:
            detail = str(exc)[:200]
            if " 401" in detail or " 403" in detail:
                return {"status": "auth_required", "detail": detail}
            return {"status": "unhealthy", "detail": detail}
        return {"status": "healthy", "detail": "ping 正常"}

    def close(self) -> None:
        self.client.close()


class McpManager:
    def __init__(self, configs: list[McpServerConfig]):
        self.configs = {config.name: config for config in configs}
        self.servers: dict[str, Any] = {
            config.name: (
                HttpMcpServer(config) if config.url else McpServer(config)
            )
            for config in configs
        }
        self.errors: list[str] = []
        self._health_cache: dict[str, dict[str, str]] = {}
        # Optional handler for server-initiated sampling/createMessage.
        self.sampling_handler: Any = None

    def _build_server(self, config: McpServerConfig) -> Any:
        if config.url:
            return HttpMcpServer(config)
        server = McpServer(config)
        server.sampling_handler = self.sampling_handler
        return server

    def start(self) -> None:
        for name, server in list(self.servers.items()):
            if hasattr(server, "sampling_handler"):
                server.sampling_handler = self.sampling_handler
            try:
                server.start()
                # initialize 成功即可视为可用；完整 ping 留给显式 probe，避免启动/列表卡住。
                self._health_cache[name] = {"status": "healthy", "detail": "已连接"}
            except (McpError, OSError) as exc:
                # Degraded mode: drop the failed server but keep the rest running.
                self.errors.append(f"{name} 启动失败（已降级跳过）：{exc}")
                self.servers.pop(name, None)
                self._health_cache[name] = {"status": "down", "detail": str(exc)[:200]}

    def cached_health(self) -> dict[str, dict[str, str]]:
        """上次探测/启动结果，不发网络请求。"""
        report: dict[str, dict[str, str]] = {}
        for name in self.servers:
            report[name] = dict(
                self._health_cache.get(name) or {"status": "unknown", "detail": "尚未探测"}
            )
        return report

    def healthcheck(self) -> dict[str, dict[str, str]]:
        report: dict[str, dict[str, str]] = {}
        for name, server in self.servers.items():
            try:
                report[name] = server.health()
            except (McpError, OSError) as exc:
                report[name] = {"status": "unhealthy", "detail": str(exc)[:200]}
            self._health_cache[name] = dict(report[name])
        return report

    def restart(self, name: str) -> dict[str, str]:
        config = self.configs.get(name)
        if config is None:
            return {"status": "error", "detail": f"未知服务器：{name}"}
        old = self.servers.pop(name, None)
        if old is not None:
            try:
                old.close()
            except OSError:
                pass
        server = self._build_server(config)
        try:
            server.start()
        except (McpError, OSError) as exc:
            self.errors.append(f"{name} 重启失败：{exc}")
            result = {"status": "down", "detail": str(exc)[:200]}
            self._health_cache[name] = dict(result)
            return result
        self.servers[name] = server
        try:
            result = server.health()
        except (McpError, OSError) as exc:
            result = {"status": "unhealthy", "detail": str(exc)[:200]}
        self._health_cache[name] = dict(result)
        return result

    def authorize(
        self, name: str, token: str, header: str = "Authorization", scheme: str = "Bearer"
    ) -> dict[str, str]:
        """Attach an HTTP auth header to one server and verify with a ping."""
        server = self.servers.get(name)
        if server is None:
            return {"status": "error", "detail": f"服务器未连接：{name}"}
        if not hasattr(server, "auth_headers"):
            return {"status": "error", "detail": "stdio 服务器不使用 HTTP 授权头"}
        server.auth_headers[header] = f"{scheme} {token}".strip()
        return server.health()

    def tool_definitions(self) -> list[tuple[str, dict[str, Any]]]:
        """(server_name, tool definition) pairs; adapters live in the tools layer."""
        definitions: list[tuple[str, dict[str, Any]]] = []
        for name, server in self.servers.items():
            try:
                tools = server.list_tools()
            except McpError as exc:
                self.errors.append(str(exc))
                continue
            for tool in tools:
                if isinstance(tool, dict) and tool.get("name"):
                    definitions.append((name, tool))
        return definitions

    def call(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        server = self.servers.get(server_name)
        if server is None:
            return f"MCP 服务器未连接：{server_name}", True
        try:
            return server.call_tool(tool_name, arguments)
        except McpError as exc:
            return str(exc), True

    def request_json(
        self, method: str, params: dict[str, Any], server_name: str = ""
    ) -> str:
        """Call a JSON-RPC method on one server (or the first if unnamed)."""
        if server_name:
            server = self.servers.get(server_name)
            if server is None:
                return f"MCP 服务器未连接：{server_name}"
        elif self.servers:
            server = next(iter(self.servers.values()))
        else:
            return "没有已连接的 MCP 服务器"
        try:
            result = server.request(method, params)
        except McpError as exc:
            return str(exc)
        return json.dumps(result, ensure_ascii=False, indent=2)

    def close(self) -> None:
        servers = list(self.servers.values())
        self.servers.clear()
        workers = [
            threading.Thread(target=server.close, daemon=True) for server in servers
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=1.0)

