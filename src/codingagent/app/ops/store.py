"""连接配置持久化（``~/.codingagent/connections.json``，权限 0600）。"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from codingagent.app.paths import config_dir, connections_path

CONFIG_DIR = config_dir()
CONNECTIONS_PATH = connections_path()

KINDS = ("ssh", "mysql", "postgres", "redis", "es")
DEFAULT_PORTS = {"ssh": 22, "mysql": 3306, "postgres": 5432, "redis": 6379, "es": 9200}
# `extra` 里可能出现的凭据字段，回显前一律打码。
SECRET_FIELDS = {"password", "passphrase", "private_key", "api_key", "token"}


@dataclass
class ConnectionProfile:
    id: str
    kind: str
    name: str
    host: str = "localhost"
    port: int = 0
    username: str = ""
    password: str = ""
    database: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def effective_port(self) -> int:
        return self.port or DEFAULT_PORTS.get(self.kind, 0)

    def target(self) -> str:
        return f"{self.host}:{self.effective_port}"

    def redacted(self) -> dict:
        """Safe-to-display view: no secrets, presence instead of values."""
        data = asdict(self)
        data.pop("password")
        data["has_password"] = bool(self.password)
        data["extra"] = {
            key: ("***" if key.lower() in SECRET_FIELDS and value else value)
            for key, value in (self.extra or {}).items()
        }
        return data


class ConnectionStore:
    def __init__(self, path: Path | None = None):
        self.path = path or CONNECTIONS_PATH
        self._profiles: dict[str, ConnectionProfile] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for item in data.get("connections", []):
            try:
                profile = ConnectionProfile(
                    id=str(item["id"]),
                    kind=str(item["kind"]),
                    name=str(item["name"]),
                    host=str(item.get("host", "localhost")),
                    port=int(item.get("port", 0)),
                    username=str(item.get("username", "")),
                    password=str(item.get("password", "")),
                    database=str(item.get("database", "")),
                    extra=dict(item.get("extra") or {}),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if profile.kind in KINDS:
                self._profiles[profile.id] = profile

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"connections": [asdict(p) for p in self._profiles.values()]}
        payload = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        # 文件里可能有密码：先建 0600 的临时文件，再原子替换，避免明文窗口期。
        tmp = self.path.with_name(f".{self.path.name}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
        os.chmod(self.path, 0o600)

    def list(self, kind: str | None = None) -> list[ConnectionProfile]:
        profiles = sorted(self._profiles.values(), key=lambda p: p.name.lower())
        if kind is None:
            return profiles
        return [p for p in profiles if p.kind == kind]

    def get(self, profile_id: str) -> ConnectionProfile | None:
        return self._profiles.get(profile_id)

    def add(
        self,
        kind: str,
        name: str,
        *,
        host: str = "localhost",
        port: int = 0,
        username: str = "",
        password: str = "",
        database: str = "",
        extra: dict | None = None,
    ) -> ConnectionProfile:
        if kind not in KINDS:
            raise ValueError(f"未知连接类型：{kind}")
        name = name.strip()
        if not name:
            raise ValueError("连接名称不能为空")
        profile = ConnectionProfile(
            id=uuid.uuid4().hex[:8],
            kind=kind,
            name=name,
            host=host.strip() or "localhost",
            port=port,
            username=username.strip(),
            password=password,
            database=database.strip(),
            extra=dict(extra or {}),
        )
        self._profiles[profile.id] = profile
        self.save()
        return profile

    def update(self, profile_id: str, **fields) -> ConnectionProfile | None:
        profile = self._profiles.get(profile_id)
        if profile is None:
            return None
        for key, value in fields.items():
            if key in ("id", "kind"):
                continue
            if hasattr(profile, key):
                setattr(profile, key, value)
        self.save()
        return profile

    def delete(self, profile_id: str) -> bool:
        if profile_id not in self._profiles:
            return False
        del self._profiles[profile_id]
        self.save()
        return True