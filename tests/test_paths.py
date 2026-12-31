from __future__ import annotations

import importlib
import os
from pathlib import Path

from codingagent.app import paths


def test_default_home_is_user_config_dir(monkeypatch) -> None:
    monkeypatch.delenv("CODINGAGENT_HOME", raising=False)
    assert paths.config_dir() == Path.home() / ".codingagent"


def test_env_override_redirects_every_path(monkeypatch, tmp_path) -> None:
    custom = tmp_path / "custom-home"
    monkeypatch.setenv("CODINGAGENT_HOME", str(custom))

    assert paths.config_dir() == custom
    assert paths.mcp_config_path() == custom / "mcp.json"
    assert paths.skills_root() == custom / "skills"
    assert paths.plugins_dir() == custom / "plugins"
    assert paths.connections_path() == custom / "connections.json"
    assert paths.approvals_path() == custom / "approvals.json"
    assert paths.telemetry_path() == custom / "telemetry" / "events.jsonl"
    assert paths.attachments_dir() == custom / "attachments"
    assert paths.webview_storage_dir() == custom / "webview-data"
    assert paths.projects_dir() == custom / "projects"


def test_blank_env_falls_back_to_home(monkeypatch) -> None:
    monkeypatch.setenv("CODINGAGENT_HOME", "   ")
    assert paths.config_dir() == Path.home() / ".codingagent"


def test_modules_resolve_constants_from_override(monkeypatch, tmp_path) -> None:
    custom = tmp_path / "isolated"
    original = os.environ.get("CODINGAGENT_HOME", "")
    monkeypatch.setenv("CODINGAGENT_HOME", str(custom))

    import codingagent.app.skills as skills_mod
    import codingagent.app.plugins as plugins_mod
    import codingagent.app.telemetry as telemetry_mod
    import codingagent.security.approval_tokens as approvals_mod
    import codingagent.engine.mcp_client as mcp_mod

    for mod in (skills_mod, plugins_mod, telemetry_mod, approvals_mod, mcp_mod):
        importlib.reload(mod)
    try:
        assert skills_mod.SKILLS_ROOT == custom / "skills"
        assert plugins_mod.PLUGINS_DIR == custom / "plugins"
        assert telemetry_mod.TELEMETRY_PATH == custom / "telemetry" / "events.jsonl"
        assert approvals_mod.APPROVALS_PATH == custom / "approvals.json"
        assert mcp_mod.mcp_config_path() == custom / "mcp.json"
    finally:
        # 还原到 conftest 的隔离 HOME 并重载，避免后续用例读到真实用户目录。
        monkeypatch.setenv("CODINGAGENT_HOME", original)
        for mod in (skills_mod, plugins_mod, telemetry_mod, approvals_mod, mcp_mod):
            importlib.reload(mod)
