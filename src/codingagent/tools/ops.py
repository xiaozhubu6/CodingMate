"""运维工具：把 ``app/ops`` 的数据库 / Redis / ES / Docker / SSH 能力交给模型。

每个工具都按「这条语句会不会改东西」决定要不要弹审批：只读语句直接跑，
写语句走权限审批（``security.policy.tool_is_read_only``）。连接凭据只在服务端
读取，工具输出里没有密码。
"""

from __future__ import annotations

import json
from typing import Callable

from codingagent.app.ops.database import QUERY_LIMIT, DbSession, statement_kind
from codingagent.app.ops.docker import DockerClient, DockerError, action_kind
from codingagent.app.ops.es import EsSession
from codingagent.app.ops.redis import RedisSession, command_kind
from codingagent.app.ops.ssh import SshSession, command_kind as remote_command_kind
from codingagent.app.ops.store import ConnectionProfile
from codingagent.security.bash_check import check_command
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema, truncate

MAX_ROWS = 1000
MAX_LOG_LINES = 2000
MAX_ES_SIZE = 200


def _profile(ctx: ToolContext, ref: str, kinds: tuple[str, ...]) -> ConnectionProfile:
    """Look a connection up by id or name, refusing the wrong kind."""
    store = ctx.state.get("connections")
    if store is None:
        raise RuntimeError("连接配置未初始化")
    needle = str(ref or "").strip().lower()
    if not needle:
        raise RuntimeError("需要 connection 参数（连接名或 id）")
    for profile in store.list():
        if profile.id == needle or profile.name.lower() == needle:
            if profile.kind not in kinds:
                raise RuntimeError(
                    f"连接「{profile.name}」是 {profile.kind}，不是 {'/'.join(kinds)}"
                )
            return profile
    available = "、".join(p.name for p in store.list()) or "（空）"
    raise RuntimeError(f"未找到连接「{ref}」。已配置：{available}")


def _table(result: dict) -> str:
    if not result["columns"]:
        return f"影响行数：{result['rowcount']}"
    lines = [" | ".join(result["columns"])]
    lines += [" | ".join(row) for row in result["rows"]]
    if result["truncated"]:
        lines.append(f"…结果超限，仅显示前 {len(result['rows'])} 行")
    return "\n".join(lines)


def _run(action: Callable[[], str]) -> ToolResult:
    """连接失败、认证错误、驱动缺失都是工具结果，不是崩溃。"""
    try:
        return ToolResult(truncate(action()))
    except Exception as exc:  # noqa: BLE001
        return ToolResult(f"失败：{exc}", is_error=True)


class OpsSqlTool(BaseTool):
    name = "OpsSql"
    read_only = False
    description = (
        "在已配置的 MySQL / PostgreSQL 连接上执行一条 SQL。省略 sql 时返回该连接的库与表。"
        "SELECT / SHOW / DESC / EXPLAIN 直接执行，写语句需要用户批准。"
    )
    input_schema = schema(
        {
            "connection": {"type": "string", "description": "连接名或 id"},
            "sql": {"type": "string", "description": "单条 SQL；省略则列库表"},
            "limit": {
                "type": "integer",
                "description": f"返回行数上限，默认 {QUERY_LIMIT}，最大 {MAX_ROWS}",
            },
        },
        ["connection"],
    )

    def read_only_for(self, args: dict) -> bool:
        sql = str(args.get("sql") or "").strip()
        if not sql:
            return True
        try:
            return statement_kind(sql) == "read"
        except ValueError:
            return False

    def validate(self, args: dict) -> str | None:
        sql = str(args.get("sql") or "").strip()
        if not sql:
            return None
        try:
            statement_kind(sql)
        except ValueError as exc:
            return str(exc)
        return None

    def execute(self, args: dict, ctx: ToolContext) -> ToolResult:
        limit = min(max(int(args.get("limit") or QUERY_LIMIT), 1), MAX_ROWS)
        sql = str(args.get("sql") or "").strip()

        def work() -> str:
            profile = _profile(ctx, str(args.get("connection") or ""), ("mysql", "postgres"))
            session = DbSession(profile)
            session.connect()
            try:
                if not sql:
                    tables = session.tables()
                    return (
                        f"连接：{profile.name} · {profile.kind} · {profile.target()} · "
                        f"当前库 {session.database}\n库：{'、'.join(session.databases())}\n"
                        f"表（{len(tables)}）：{'、'.join(tables[:80])}"
                    )
                result = session.query(sql, limit, allow_write=statement_kind(sql) == "write")
                head = f"{profile.name} · {session.database}"
                if result["columns"]:
                    head += f" · {len(result['rows'])} 行"
                return f"{head}\n{_table(result)}"
            finally:
                session.close()

        return _run(work)


class OpsRedisTool(BaseTool):
    name = "OpsRedis"
    read_only = False
    description = (
        '在已配置的 Redis 连接上执行一条命令，如 "HGETALL session:42"。省略命令返回 INFO 摘要。'
        "GET / HGETALL / TTL / SCAN / INFO 等只读命令直接执行，写命令需要批准，"
        "FLUSHALL / KEYS / EVAL 等永久拒绝。"
    )
    input_schema = schema(
        {
            "connection": {"type": "string", "description": "连接名或 id"},
            "command": {"type": "string", "description": "Redis 命令行（不含连接名）"},
        },
        ["connection"],
    )

    def read_only_for(self, args: dict) -> bool:
        line = str(args.get("command") or "").strip()
        if not line:
            return True
        try:
            return command_kind(line) == "read"
        except ValueError:
            return False

    def validate(self, args: dict) -> str | None:
        line = str(args.get("command") or "").strip()
        if not line:
            return None
        try:
            command_kind(line)
        except ValueError as exc:
            return str(exc)
        return None

    def execute(self, args: dict, ctx: ToolContext) -> ToolResult:
        line = str(args.get("command") or "").strip()

        def work() -> str:
            profile = _profile(ctx, str(args.get("connection") or ""), ("redis",))
            session = RedisSession(profile)
            session.connect()
            try:
                if not line:
                    info = session.info()
                    return f"{profile.name} · " + " · ".join(
                        f"{key}={value}" for key, value in info.items()
                    )
                output = session.execute(
                    line, allow_write=command_kind(line) == "write"
                )
                return f"{profile.name} · {line}\n{output}"
            finally:
                session.close()

        return _run(work)


class OpsEsSearchTool(BaseTool):
    name = "OpsEsSearch"
    read_only = True
    description = (
        "在已配置的 Elasticsearch 连接上检索。省略 index 返回集群健康与索引列表；"
        "index + query 检索（query 可为关键词或 JSON 查询体）；index + doc_id 取单篇。只读，不写入。"
    )
    input_schema = schema(
        {
            "connection": {"type": "string", "description": "连接名或 id"},
            "index": {"type": "string", "description": "索引名或前缀通配，如 codingagent-*"},
            "query": {"type": "string", "description": "关键词或 JSON 查询体"},
            "doc_id": {"type": "string", "description": "文档 id，配合 index 使用"},
            "size": {"type": "integer", "description": f"返回条数，默认 20，最大 {MAX_ES_SIZE}"},
        },
        ["connection"],
    )

    def execute(self, args: dict, ctx: ToolContext) -> ToolResult:
        index = str(args.get("index") or "").strip()
        doc_id = str(args.get("doc_id") or "").strip()
        query = str(args.get("query") or "").strip()
        size = min(max(int(args.get("size") or 20), 1), MAX_ES_SIZE)

        def work() -> str:
            profile = _profile(ctx, str(args.get("connection") or ""), ("es",))
            session = EsSession(profile)
            session.connect()
            try:
                if not index:
                    health = session.health()
                    rows = session.indices()
                    lines = [
                        f"集群 {health['cluster']} · {health['status']} · "
                        f"{health['nodes']} 节点 · {len(rows)} 个索引"
                    ]
                    lines += [
                        f"{row['index']}  {row['health']}  docs={row['docs']}  size={row['size']}"
                        for row in rows[:80]
                    ]
                    return "\n".join(lines)
                if doc_id:
                    return json.dumps(
                        session.get_doc(index, doc_id), ensure_ascii=False, indent=2
                    )
                result = session.search(index, query, size)
                lines = [f"{index} · 命中 {result['total']} · took {result['took_ms']}ms"]
                for hit in result["hits"]:
                    source = json.dumps(hit["source"], ensure_ascii=False)
                    lines.append(f"{hit['id']}  {source[:500]}")
                return "\n".join(lines) or f"{index} · 无命中"
            finally:
                session.close()

        return _run(work)


class OpsDockerTool(BaseTool):
    name = "OpsDocker"
    read_only = False
    description = (
        "操作本机 docker CLI。ps / images / inspect / logs / version 直接执行；"
        "start / stop / restart / rm / rmi / kill 需要批准，且不会强制删除。"
    )
    input_schema = schema(
        {
            "action": {
                "type": "string",
                "description": "docker 子命令",
                "enum": [
                    "ps", "images", "inspect", "logs", "version",
                    "start", "stop", "restart", "rm", "rmi", "kill",
                ],
            },
            "name": {"type": "string", "description": "容器名或镜像引用"},
            "tail": {
                "type": "integer",
                "description": f"日志行数，默认 200，最大 {MAX_LOG_LINES}",
            },
        },
        ["action"],
    )

    def read_only_for(self, args: dict) -> bool:
        try:
            return action_kind(str(args.get("action") or "")) == "read"
        except DockerError:
            return False

    def validate(self, args: dict) -> str | None:
        try:
            action_kind(str(args.get("action") or ""))
        except DockerError as exc:
            return str(exc)
        return None

    def execute(self, args: dict, ctx: ToolContext) -> ToolResult:
        action = str(args.get("action") or "").strip().lower()
        name = str(args.get("name") or "").strip()
        tail = min(max(int(args.get("tail") or 200), 1), MAX_LOG_LINES)

        def work() -> str:
            client = DockerClient()
            if action == "version":
                return f"docker server {client.version()}"
            if action == "ps":
                rows = client.containers(all=True)
                lines = [f"容器（{len(rows)}）："]
                lines += [
                    f"{row.get('Names') or row.get('Name') or '?'}  "
                    f"{row.get('Status', '?')}  {row.get('Image', '?')}"
                    for row in rows
                ]
                return "\n".join(lines)
            if action == "images":
                rows = client.images()
                lines = [f"镜像（{len(rows)}）："]
                lines += [
                    f"{row.get('Repository', '?')}:{row.get('Tag', '?')}  {row.get('Size', '?')}"
                    for row in rows
                ]
                return "\n".join(lines)
            if not name:
                raise RuntimeError(f"{action} 需要 name 参数")
            if action == "logs":
                return f"{name} · 最近 {tail} 行\n{client.logs(name, tail)}"
            if action == "inspect":
                return json.dumps(client.inspect(name), ensure_ascii=False, indent=2)
            if action == "rm":
                client.remove_container(name)
            elif action == "rmi":
                client.remove_image(name)
            else:
                client.container_action(name, action)
            return f"docker {action} {name} · 完成"

        return _run(work)


class OpsRemoteExecTool(BaseTool):
    name = "OpsRemoteExec"
    read_only = False
    description = (
        "在已配置的 SSH 连接上执行一条命令。ls / cat / ps / df / journalctl / "
        "systemctl status 等只读命令直接执行；其余命令需要批准；"
        "sudo、关机、递归删除根目录等被硬拒绝。"
    )
    input_schema = schema(
        {
            "connection": {"type": "string", "description": "连接名或 id"},
            "command": {"type": "string", "description": "远程命令"},
            "timeout": {"type": "integer", "description": "超时秒数，默认 60，最大 300"},
        },
        ["connection", "command"],
    )

    def read_only_for(self, args: dict) -> bool:
        try:
            return remote_command_kind(str(args.get("command") or "")) == "read"
        except ValueError:
            return False

    def validate(self, args: dict) -> str | None:
        command = str(args.get("command") or "")
        deny = check_command(command)
        if deny:
            return deny
        try:
            remote_command_kind(command)
        except ValueError as exc:
            return str(exc)
        return None

    def execute(self, args: dict, ctx: ToolContext) -> ToolResult:
        command = str(args["command"])
        timeout = min(max(int(args.get("timeout") or 60), 1), 300)

        def work() -> str:
            profile = _profile(ctx, str(args.get("connection") or ""), ("ssh",))
            session = SshSession(profile)
            session.connect()
            try:
                for warning in session.warnings(command):
                    if ctx.notify is not None:
                        ctx.notify(f"远程命令风险提示：{warning}")
                code, out, err = session.exec(
                    command, timeout, allow_write=remote_command_kind(command) == "write"
                )
            finally:
                session.close()
            parts = [f"{profile.name} · {profile.target()} · {command}"]
            if out.strip():
                parts.append(out.rstrip())
            if err.strip():
                parts.append(f"[stderr]\n{err.rstrip()}")
            parts.append(f"[exit {code}]")
            return "\n".join(parts)

        return _run(work)
