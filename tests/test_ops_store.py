from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from codingagent.app.ops.store import ConnectionStore


def test_add_list_get_roundtrip(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    profile = store.add(
        "ssh",
        "生产机",
        host="10.0.0.1",
        port=2222,
        username="deploy",
        password="secret",
        extra={"key_path": "~/.ssh/id_rsa"},
    )
    assert profile.id
    assert profile.effective_port == 2222
    assert store.get(profile.id) is profile
    assert [p.name for p in store.list("ssh")] == ["生产机"]
    assert store.list("redis") == []


def test_default_ports(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    for kind, port in (("ssh", 22), ("mysql", 3306), ("postgres", 5432), ("redis", 6379), ("es", 9200)):
        profile = store.add(kind, f"{kind}-默认")
        assert profile.effective_port == port


def test_persistence_and_permissions(tmp_path: Path) -> None:
    path = tmp_path / "connections.json"
    store = ConnectionStore(path)
    profile = store.add("mysql", "本地库", username="root", password="pw", database="app")
    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600

    reloaded = ConnectionStore(path)
    loaded = reloaded.get(profile.id)
    assert loaded is not None
    assert loaded.password == "pw"
    assert loaded.database == "app"
    assert loaded.target() == "localhost:3306"


def test_update_and_delete(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    profile = store.add("redis", "缓存")
    store.update(profile.id, host="10.0.0.2", port=6380, id="hacked", kind="ssh")
    updated = store.get(profile.id)
    assert updated.host == "10.0.0.2"
    assert updated.port == 6380
    assert updated.kind == "redis"
    assert store.delete(profile.id)
    assert store.get(profile.id) is None
    assert not store.delete(profile.id)
    assert store.update("missing", host="x") is None


def test_validation(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    with pytest.raises(ValueError):
        store.add("oracle", "不支持")
    with pytest.raises(ValueError):
        store.add("ssh", "   ")


def test_corrupt_file_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "connections.json"
    path.write_text("{not json", encoding="utf-8")
    store = ConnectionStore(path)
    assert store.list() == []

    path.write_text(
        json.dumps({"connections": [{"id": "a", "kind": "ssh", "name": "ok"}, {"bad": 1}]}),
        encoding="utf-8",
    )
    store = ConnectionStore(path)
    assert [p.name for p in store.list()] == ["ok"]

def test_redacted_keeps_credentials_out(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    profile = store.add(
        "es",
        "日志集群",
        username="elastic",
        password="pw-value",
        extra={"api_key": "ApiKey secret", "url": "http://10.0.0.9:9200", "verify_tls": False},
    )
    view = profile.redacted()
    assert "password" not in view
    assert view["has_password"] is True
    assert view["extra"]["api_key"] == "***"
    assert view["extra"]["url"] == "http://10.0.0.9:9200"
    assert view["extra"]["verify_tls"] is False
    dumped = json.dumps(view, ensure_ascii=False)
    assert "pw-value" not in dumped and "secret" not in dumped


def test_blank_profile_has_no_password_flag(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    assert store.add("redis", "缓存").redacted()["has_password"] is False
