"""Redis 会话：键浏览、值预览与命令执行。"""

from __future__ import annotations

import json
import shlex

from codingagent.app import ops
from codingagent.app.ops.store import ConnectionProfile

CONNECT_TIMEOUT = 10
SCAN_COUNT = 200
PREVIEW_ITEMS = 500
PREVIEW_CHARS = 10_000

# 只读命令：可以直接跑。表里没有的一律当成写。
READ_COMMANDS = frozenset(
    {
        "GET", "MGET", "GETRANGE", "STRLEN", "SUBSTR", "TTL", "PTTL", "EXPIRETIME",
        "PEXPIRETIME", "TYPE", "EXISTS", "OBJECT", "BITCOUNT", "BITPOS",
        "GETBIT", "SCAN", "HSCAN", "SSCAN", "ZSCAN", "HRANDFIELD", "SRANDFIELD",
        "ZRANDMEMBER", "HGET", "HMGET", "HGETALL", "HKEYS", "HVALS", "HLEN",
        "HEXISTS", "LINDEX", "LLEN", "LRANGE", "LPOS", "SMEMBERS", "SISMEMBER",
        "SMISMEMBER", "SCARD", "SDIFF", "SINTER", "SUNION", "ZRANGE",
        "ZRANGEBYSCORE", "ZRANGEBYLEX", "ZREVRANGE", "ZREVRANGEBYSCORE", "ZRANK",
        "ZREVRANK", "ZCARD", "ZSCORE", "ZMSCORE", "ZCOUNT", "ZLEXCOUNT",
        "GEOPOS", "GEODIST", "GEOHASH", "DBSIZE", "INFO", "XLEN", "XRANGE",
        "XREVRANGE", "XINFO", "XPENDING", "XREAD",
    }
)

# 永远拒绝：清库、停服务、阻塞事件循环，以及能绕过本白名单的脚本入口。
DENIED_COMMANDS = frozenset(
    {
        "FLUSHALL", "FLUSHDB", "SHUTDOWN", "DEBUG", "KEYS", "RESTORE", "MIGRATE",
        "SLAVEOF", "REPLICAOF", "EVAL", "EVALSHA", "EVAL_RO", "FCALL", "FCALL_RO",
        "SCRIPT",
    }
)


def command_kind(line: str) -> str:
    """``"read"`` or ``"write"`` for a redis CLI line; unknown verbs are writes."""
    parts = shlex.split(line)
    if not parts:
        raise ValueError("命令不能为空")
    verb = parts[0].upper()
    if verb in DENIED_COMMANDS:
        raise ValueError(f"{verb} 不允许通过 agent 执行")
    return "read" if verb in READ_COMMANDS else "write"


def _format_result(value) -> str:
    if value is None:
        return "(nil)"
    if isinstance(value, bool):
        return "OK" if value else "(false)"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        if not value:
            return "(empty)"
        return "\n".join(f"{i + 1}) {_format_result(item)}" for i, item in enumerate(value))
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, indent=2)
    return str(value)


class RedisSession:
    def __init__(self, profile: ConnectionProfile):
        self.profile = profile
        self._client = None

    @property
    def connected(self) -> bool:
        return self._client is not None

    def connect(self) -> None:
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError("缺少 redis，请先安装：pip install redis") from exc
        try:
            db = int(self.profile.extra.get("db", 0))
        except (TypeError, ValueError):
            db = 0
        self._client = redis.Redis(
            host=self.profile.host,
            port=self.profile.effective_port,
            username=self.profile.username or None,
            password=self.profile.password or None,
            db=db,
            decode_responses=True,
            socket_connect_timeout=CONNECT_TIMEOUT,
            socket_timeout=CONNECT_TIMEOUT,
        )
        try:
            self._client.ping()
        except Exception:
            self.close()
            raise
        ops.track(self)

    def _require(self):
        if self._client is None:
            raise RuntimeError("Redis 未连接")
        return self._client

    def info(self) -> dict:
        client = self._require()
        server = client.info("server")
        clients = client.info("clients")
        keyspace = client.info("keyspace")
        total_keys = sum(
            int(stats.get("keys", 0)) for stats in keyspace.values() if isinstance(stats, dict)
        )
        return {
            "version": server.get("redis_version", "?"),
            "mode": server.get("redis_mode", "?"),
            "os": server.get("os", "?"),
            "uptime_days": int(server.get("uptime_in_seconds", 0)) // 86400,
            "clients": clients.get("connected_clients", "?"),
            "keys": total_keys,
            "db": self.profile.extra.get("db", 0),
        }

    def scan(self, pattern: str = "*", cursor: int = 0, count: int = SCAN_COUNT) -> tuple[int, list[dict]]:
        client = self._require()
        next_cursor, keys = client.scan(cursor=cursor, match=pattern or "*", count=count)
        items: list[dict] = []
        if keys:
            pipe = client.pipeline(transaction=False)
            for key in keys:
                pipe.type(key)
                pipe.ttl(key)
            results = pipe.execute()
            for i, key in enumerate(keys):
                items.append(
                    {"key": key, "type": results[i * 2], "ttl": results[i * 2 + 1]}
                )
        return int(next_cursor), items

    def value(self, key: str) -> dict:
        client = self._require()
        kind = client.type(key)
        if kind == "none":
            return {"type": "none", "value": "(键不存在)", "truncated": False}
        if kind == "string":
            raw = client.get(key) or ""
        elif kind == "hash":
            raw = json.dumps(client.hgetall(key), ensure_ascii=False, indent=2)
        elif kind == "list":
            length = client.llen(key)
            raw = "\n".join(client.lrange(key, 0, PREVIEW_ITEMS - 1))
            if length > PREVIEW_ITEMS:
                raw += f"\n…共 {length} 项，仅显示前 {PREVIEW_ITEMS} 项"
        elif kind == "set":
            _cursor, members = client.sscan(key, count=PREVIEW_ITEMS)
            raw = "\n".join(sorted(members))
        elif kind == "zset":
            pairs = client.zrange(key, 0, PREVIEW_ITEMS - 1, withscores=True)
            raw = "\n".join(f"{score}\t{member}" for member, score in pairs)
        else:
            raw = f"({kind} 类型暂不支持预览)"
        truncated = len(raw) > PREVIEW_CHARS
        return {"type": kind, "value": raw[:PREVIEW_CHARS], "truncated": truncated}

    def execute(self, line: str, *, allow_write: bool = False) -> str:
        client = self._require()
        kind = command_kind(line)
        if kind == "write" and not allow_write:
            raise RuntimeError("该命令会改动数据，需先经批准再以 allow_write 执行")
        parts = shlex.split(line)
        result = client.execute_command(*parts)
        return _format_result(result)

    def delete(self, key: str) -> int:
        return int(self._require().delete(key))

    def close(self) -> None:
        ops.untrack(self)
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None