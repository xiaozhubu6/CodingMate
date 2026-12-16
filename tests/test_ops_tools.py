"""运维工具：分类、审批接线与输出内容。连接用假的，不碰真库。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from codingagent.app.ops.store import ConnectionProfile
from codingagent.security.policy import FULL_ACCESS, READ_ONLY, WORKSPACE_WRITE, Policy
from codingagent.tools.ops import (
    OpsDockerTool,
    OpsEsSearchTool,
    OpsRedisTool,
    OpsRemoteExecTool,
    OpsSqlTool,
)
from codingagent.tools.registry import default_registry


class FakeStore:
    def __init__(self, profiles: list[ConnectionProfile]):
        self._profiles = profiles

    def list(self, kind: str | None = None) -> list[ConnectionProfile]:
        return [p for p in self._profiles if kind is None or p.kind == kind]


PROFILES = [
    ConnectionProfile(id="m1", kind="mysql", name="dev-mysql", password="pw"),
    ConnectionProfile(id="r1", kind="redis", name="cache", password="rpass"),
    ConnectionProfile(id="e1", kind="es", name="logs-es", extra={"api_key": "k"}),
    ConnectionProfile(id="s1", kind="ssh", name="prod", username="deploy", password="s pass"),
]


@pytest.fixture
def ctx():
    from codingagent.tools.base import ToolContext

    return ToolContext(workspace=Path("/tmp"), state={"connections": FakeStore(PROFILES)})


class RecordingDb:
    last: "RecordingDb | None" = None

    def __init__(self, profile):
        self.profile = profile
        self.queries: list[tuple[str, int, bool]] = []
        self.closed = False
        RecordingDb.last = self

    def connect(self, database: str = "") -> None:
        self.database = database or self.profile.database

    def databases(self):
        return ["app", "test"]

    def tables(self):
        return ["users", "orders"]

    def query(self, sql, limit, *, allow_write=False):
        self.queries.append((sql, limit, allow_write))
        return {
            "columns": ["id", "name"],
            "rows": [["1", "a"]],
            "rowcount": 1,
            "truncated": False,
        }

    def close(self):
        self.closed = True


def test_registry_has_five_ops_tools() -> None:
    registry = default_registry()
    for name in ("OpsSql", "OpsRedis", "OpsEsSearch", "OpsDocker", "OpsRemoteExec"):
        tool = registry.get(name)
        assert tool is not None and tool.description and tool.input_schema["type"] == "object"
    assert len(registry.all()) == 54
    # Browser 是混合读写工具：注册存在且按 action 动态判定只读
    browser = registry.get("Browser")
    assert browser is not None
    assert browser.read_only_for({"action": "snapshot"}) is True
    assert browser.read_only_for({"action": "navigate"}) is False
    assert browser.read_only_for({"action": "click"}) is False


def test_sql_tool_classification_and_approval(ctx, monkeypatch) -> None:
    monkeypatch.setattr("codingagent.tools.ops.DbSession", RecordingDb)
    tool = OpsSqlTool()
    policy = Policy(mode=WORKSPACE_WRITE)

    read = {"connection": "dev-mysql", "sql": "SELECT * FROM users"}
    write = {"connection": "dev-mysql", "sql": "DELETE FROM users WHERE id=1"}
    assert policy.authorize(tool, read).kind == "allow"
    assert policy.authorize(tool, write).kind == "ask"
    assert Policy(mode=READ_ONLY).authorize(tool, write).kind == "deny"
    assert Policy(mode=FULL_ACCESS).authorize(tool, write).kind == "allow"

    result = tool.execute(read, ctx)
    assert not result.is_error and "id | name" in result.output
    assert RecordingDb.last.queries[-1][2] is False
    assert RecordingDb.last.closed

    result = tool.execute(write, ctx)
    assert not result.is_error
    assert RecordingDb.last.queries[-1][2] is True


def test_sql_tool_browses_without_sql_and_caps_limit(ctx, monkeypatch) -> None:
    monkeypatch.setattr("codingagent.tools.ops.DbSession", RecordingDb)
    tool = OpsSqlTool()
    out = tool.execute({"connection": "dev-mysql"}, ctx).output
    assert "dev-mysql · mysql · localhost:3306" in out
    assert "users、orders" in out
    assert "pw" not in out

    tool.execute({"connection": "m1", "sql": "SELECT 1", "limit": 999999}, ctx)
    assert RecordingDb.last.queries[-1][1] == 1000


def test_sql_tool_refuses_bad_targets(ctx) -> None:
    tool = OpsSqlTool()
    assert tool.validate({"connection": "x", "sql": "SELECT 1; DROP TABLE t"}) == "一次只能执行一条语句"
    assert tool.validate({"connection": "x", "sql": ""}) is None
    missing = tool.execute({"connection": "nope", "sql": "SELECT 1"}, ctx)
    assert missing.is_error and "dev-mysql" in missing.output
    wrong = tool.execute({"connection": "cache", "sql": "SELECT 1"}, ctx)
    assert wrong.is_error and "是 redis" in wrong.output


class RecordingRedis:
    last: "RecordingRedis | None" = None

    def __init__(self, profile):
        self.profile = profile
        self.calls: list[tuple[str, bool]] = []
        RecordingRedis.last = self

    def connect(self):
        pass

    def info(self):
        return {"version": "7.2.0", "keys": 4}

    def execute(self, line, *, allow_write=False):
        self.calls.append((line, allow_write))
        return "value"

    def close(self):
        pass


def test_redis_tool_whitelist_and_plumbing(ctx, monkeypatch) -> None:
    monkeypatch.setattr("codingagent.tools.ops.RedisSession", RecordingRedis)
    tool = OpsRedisTool()
    policy = Policy(mode=WORKSPACE_WRITE)

    assert policy.authorize(tool, {"connection": "cache", "command": "HGETALL h"}).kind == "allow"
    assert policy.authorize(tool, {"connection": "cache", "command": "DEL h"}).kind == "ask"
    assert tool.validate({"connection": "cache", "command": "FLUSHALL"}).endswith("不允许通过 agent 执行")

    assert tool.execute({"connection": "cache"}, ctx).output == "cache · version=7.2.0 · keys=4"
    tool.execute({"connection": "cache", "command": "SET a 1"}, ctx)
    assert RecordingRedis.last.calls[-1] == ("SET a 1", True)


class RecordingEs:
    def __init__(self, profile):
        self.profile = profile

    def connect(self):
        pass

    def health(self):
        return {"cluster": "docker", "status": "yellow", "nodes": 1, "shards": 12}

    def indices(self):
        return [{"index": "logs-2026.12", "health": "green", "status": "open", "docs": "8123", "size": "4mb"}]

    def search(self, index, query, size):
        assert query == "timeout"
        return {"total": 1, "took_ms": 4, "hits": [{"id": "1", "score": 1.0, "source": {"msg": "timeout"}}]}

    def get_doc(self, index, doc_id):
        return {"_id": doc_id, "_source": {"msg": "timeout"}}

    def close(self):
        pass


def test_es_tool_is_read_only_and_browses(ctx, monkeypatch) -> None:
    monkeypatch.setattr("codingagent.tools.ops.EsSession", RecordingEs)
    tool = OpsEsSearchTool()
    assert Policy(mode=READ_ONLY).authorize(tool, {"connection": "logs-es"}).kind == "allow"

    browse = tool.execute({"connection": "logs-es"}, ctx).output
    assert "logs-2026.12" in browse and "yellow" in browse
    assert "timeout" in tool.execute({"connection": "logs-es", "index": "logs-*", "query": "timeout"}, ctx).output
    assert '"_id": "1"' in tool.execute(
        {"connection": "logs-es", "index": "logs-2026.12", "doc_id": "1"}, ctx
    ).output


class RecordingDocker:
    def __init__(self, host: str = ""):
        self.host = host
        self.calls: list[str] = []

    def version(self):
        return "27.1.0"

    def containers(self, all: bool = True):
        self.calls.append("ps")
        return [{"Names": "web", "Status": "Up 2h", "Image": "nginx"}]

    def images(self):
        return [{"Repository": "nginx", "Tag": "latest", "Size": "190MB"}]

    def inspect(self, name):
        return {"Name": name}

    def logs(self, name, tail):
        self.calls.append(f"logs:{tail}")
        return "boom"

    def container_action(self, name, action):
        self.calls.append(f"{action}:{name}")

    def remove_container(self, name, force: bool = False):
        self.calls.append(f"rm:{name}:{force}")

    def remove_image(self, name, force: bool = False):
        self.calls.append(f"rmi:{name}:{force}")


def test_docker_tool_classification_and_no_force(ctx, monkeypatch) -> None:
    monkeypatch.setattr("codingagent.tools.ops.DockerClient", RecordingDocker)
    tool = OpsDockerTool()
    policy = Policy(mode=WORKSPACE_WRITE)

    assert policy.authorize(tool, {"action": "logs", "name": "web"}).kind == "allow"
    assert policy.authorize(tool, {"action": "stop", "name": "web"}).kind == "ask"
    assert tool.validate({"action": "build"}) == "不支持的 docker 操作：build"
    assert tool.validate({"action": "logs"}) is None

    assert "web  Up 2h  nginx" in tool.execute({"action": "ps"}, ctx).output
    assert "最近 3 行" in tool.execute({"action": "logs", "name": "web", "tail": 3}, ctx).output
    assert tool.execute({"action": "stop", "name": "web"}, ctx).output.endswith("完成")
    assert tool.execute({"action": "rm", "name": "web"}, ctx).output.endswith("完成")


def test_remote_exec_tool_gate(ctx, monkeypatch) -> None:
    calls: list[tuple[str, bool]] = []

    class RecordingSsh:
        def __init__(self, profile):
            self.profile = profile

        def connect(self):
            self.cwd = "/home/deploy"

        def warnings(self, command):
            return ["kill -9 不给进程清理机会"] if "kill" in command else []

        def exec(self, command, timeout, *, allow_write=False):
            calls.append((command, allow_write))
            return 0, "ok\n", "" if "kill" not in command else "killed\n"

        def close(self):
            pass

    monkeypatch.setattr("codingagent.tools.ops.SshSession", RecordingSsh)
    tool = OpsRemoteExecTool()
    policy = Policy(mode=WORKSPACE_WRITE)

    assert policy.authorize(tool, {"connection": "prod", "command": "df -h"}).kind == "allow"
    assert policy.authorize(tool, {"connection": "prod", "command": "rm -f /tmp/x"}).kind == "ask"
    assert tool.validate({"connection": "prod", "command": "sudo reboot"}).startswith("命令被安全策略拒绝")

    notes: list[str] = []
    ctx.notify = notes.append
    out = tool.execute({"connection": "prod", "command": "kill 4242"}, ctx)
    assert "killed" in out.output and "[exit 0]" in out.output
    assert notes and "风险提示" in notes[0]
    assert calls[-1] == ("kill 4242", True)
    assert "s pass" not in out.output


def test_missing_connection_store_reports_cleanly(ctx) -> None:
    from codingagent.tools.base import ToolContext

    empty = ToolContext(workspace=Path("/tmp"))
    for tool, args in (
        (OpsSqlTool(), {"connection": "x", "sql": "SELECT 1"}),
        (OpsRedisTool(), {"connection": "x", "command": "GET a"}),
        (OpsEsSearchTool(), {"connection": "x"}),
        (OpsRemoteExecTool(), {"connection": "x", "command": "ls"}),
    ):
        result = tool.execute(args, empty)
        assert result.is_error and "连接配置未初始化" in result.output
