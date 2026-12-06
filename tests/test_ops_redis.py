from __future__ import annotations

import pytest

from codingagent.app.ops.redis import RedisSession, _format_result, command_kind
from codingagent.app.ops.store import ConnectionProfile


class FakePipeline:
    def __init__(self, client: "FakeRedis"):
        self.client = client
        self.ops: list[tuple] = []

    def type(self, key):
        self.ops.append(("type", key))

    def ttl(self, key):
        self.ops.append(("ttl", key))

    def execute(self):
        out = []
        for op, key in self.ops:
            out.append(self.client.types.get(key, "string") if op == "type" else self.client.ttls.get(key, -1))
        return out


class FakeRedis:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.commands: list[tuple] = []
        self.types = {"s": "string", "h": "hash", "l": "list", "z": "zset"}
        self.ttls = {"s": 60, "h": -1, "l": -1, "z": -1}
        self.closed = False

    def ping(self):
        return True

    def info(self, section):
        if section == "server":
            return {"redis_version": "7.2.0", "redis_mode": "standalone", "os": "Linux", "uptime_in_seconds": 172800}
        if section == "clients":
            return {"connected_clients": 4}
        return {"db0": {"keys": 4}}

    def scan(self, cursor=0, match="*", count=10):
        keys = [k for k in self.types if match == "*" or k.startswith(match.rstrip("*"))]
        return 0, keys

    def pipeline(self, transaction=False):
        return FakePipeline(self)

    def type(self, key):
        return self.types.get(key, "none")

    def get(self, key):
        return "value"

    def hgetall(self, key):
        return {"f": "v"}

    def llen(self, key):
        return 2

    def lrange(self, key, start, stop):
        return ["a", "b"]

    def sscan(self, key, count=10):
        return 0, ["m2", "m1"]

    def zrange(self, key, start, stop, withscores=False):
        return [("m1", 1.0), ("m2", 2.0)]

    def delete(self, key):
        self.types.pop(key, None)
        return 1

    def execute_command(self, *parts):
        self.commands.append(parts)
        if parts[0] == "ECHO":
            return parts[1]
        if parts[0] == "LPUSH":
            return 3
        return None

    def close(self):
        self.closed = True


@pytest.fixture
def session(monkeypatch) -> RedisSession:
    import redis

    monkeypatch.setattr(redis, "Redis", FakeRedis)
    profile = ConnectionProfile(id="t", kind="redis", name="r", password="pw", extra={"db": "2"})
    s = RedisSession(profile)
    s.connect()
    return s


def test_connect_and_info(session) -> None:
    assert session.connected
    assert session._client.kwargs["db"] == 2
    assert session._client.kwargs["password"] == "pw"
    info = session.info()
    assert info["version"] == "7.2.0" and info["keys"] == 4 and info["uptime_days"] == 2


def test_scan_and_values(session) -> None:
    cursor, items = session.scan("*")
    assert cursor == 0
    by_key = {i["key"]: i for i in items}
    assert by_key["s"]["ttl"] == 60 and by_key["h"]["type"] == "hash"

    assert session.value("s")["value"] == "value"
    assert '"f": "v"' in session.value("h")["value"]
    assert session.value("l")["value"] == "a\nb"
    assert session.value("z")["value"] == "1.0\tm1\n2.0\tm2"
    assert session.value("missing")["type"] == "none"


def test_execute_and_delete(session) -> None:
    assert session.execute("ECHO hello", allow_write=True) == "hello"
    assert session.execute("LPUSH l x", allow_write=True) == "3"
    assert session.execute("GET none") == "(nil)"
    assert session.delete("s") == 1
    session.close()
    assert not session.connected
    with pytest.raises(RuntimeError):
        session.info()


def test_command_kind_splits_read_from_write() -> None:
    assert command_kind("GET a") == "read"
    assert command_kind("hgetall h") == "read"
    assert command_kind("SCAN 0 MATCH x COUNT 10") == "read"
    assert command_kind("SET a 1") == "write"
    assert command_kind("DEL a") == "write"
    assert command_kind("EXPIRE a 60") == "write"
    assert command_kind("SOMEUNKNOWN a") == "write"


def test_denied_commands_never_run() -> None:
    for line in ("FLUSHALL", "FLUSHDB", "KEYS *", "EVAL x 0", "SHUTDOWN", "SCRIPT LOAD x"):
        with pytest.raises(ValueError, match="不允许"):
            command_kind(line)


def test_execute_requires_allow_write_for_mutations(session) -> None:
    with pytest.raises(RuntimeError, match="改动数据"):
        session.execute("LPUSH l x")
    with pytest.raises(ValueError, match="不允许"):
        session.execute("FLUSHALL")
    with pytest.raises(ValueError, match="为空"):
        session.execute("   ")
    assert session._client.commands == []


def test_format_result() -> None:
    assert _format_result(None) == "(nil)"
    assert _format_result(True) == "OK"
    assert _format_result([]) == "(empty)"
    assert _format_result(["a", 2]) == "1) a\n2) 2"
    assert _format_result({"k": "v"}) == '{\n  "k": "v"\n}'