from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge


def test_missing_config_requires_workspace_selection(tmp_path: Path) -> None:
    settings = Settings.load(tmp_path / "missing.json")
    assert settings.workspace_selected is False


def test_legacy_config_without_flag_stays_selected(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"workspace": str(tmp_path), "model": "gpt-4o"}), encoding="utf-8")
    settings = Settings.load(path)
    assert settings.workspace_selected is True


def test_explicit_unselected_flag_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"workspace": str(tmp_path), "workspace_selected": False}),
        encoding="utf-8",
    )
    settings = Settings.load(path)
    assert settings.workspace_selected is False


def test_state_exposes_branch_and_selection(tmp_path: Path) -> None:
    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(tmp_path / "config.json"),
        api_key="k",
        workspace_selected=True,
    )
    controller = AgentController(settings)
    try:
        app = create_app(ServerBridge(controller), "tok")
        with TestClient(app) as client:
            data = client.get("/api/state", headers={"X-API-Token": "tok"}).json()
        assert data["workspace_selected"] is True
        assert data["key_configured"] is True
        assert "branch" in data
    finally:
        controller.shutdown()


def test_tree_skips_dependency_directories(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("ok\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x=1\n", encoding="utf-8")
    junk = tmp_path / "node_modules" / "pkg"
    junk.mkdir(parents=True)
    (junk / "index.js").write_text("secret\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("x\n", encoding="utf-8")

    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(tmp_path / "config.json"),
        api_key="k",
    )
    controller = AgentController(settings)
    try:
        app = create_app(ServerBridge(controller), "tok")
        with TestClient(app) as client:
            tree = client.get("/api/files/tree", headers={"X-API-Token": "tok"}).json()["tree"]
        names = {node["n"] for node in tree}
        assert "README.md" in names
        assert "src" in names
        assert "node_modules" not in names
        assert ".venv" not in names
    finally:
        controller.shutdown()


def test_send_requires_workspace_and_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(tmp_path / "config.json"),
        workspace_selected=False,
        api_key="",
    )
    controller = AgentController(settings)
    try:
        app = create_app(ServerBridge(controller), "tok")
        with TestClient(app) as client:
            headers = {"X-API-Token": "tok"}
            denied = client.post("/api/send", headers=headers, json={"text": "hi"})
            assert denied.status_code == 409
            tree = client.get("/api/files/tree", headers=headers)
            assert tree.status_code == 409
            settings.workspace_selected = True
            settings.api_key = ""
            missing_key = client.post("/api/send", headers=headers, json={"text": "hi"})
            assert missing_key.status_code == 400
    finally:
        controller.shutdown()


def test_close_workspace_unselects_and_persists(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(config_path),
        api_key="k",
        workspace_selected=True,
    )
    settings.save()
    controller = AgentController(settings)
    try:
        app = create_app(ServerBridge(controller), "tok")
        with TestClient(app) as client:
            headers = {"X-API-Token": "tok"}
            closed = client.post("/api/workspace/close", headers=headers)
            assert closed.status_code == 200
            state = client.get("/api/state", headers=headers).json()
            assert state["workspace_selected"] is False
            tree = client.get("/api/files/tree", headers=headers)
            assert tree.status_code == 409
        loaded = Settings.load(config_path)
        assert loaded.workspace_selected is False
    finally:
        controller.shutdown()


def test_close_workspace_rejected_while_running(tmp_path: Path) -> None:
    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(tmp_path / "config.json"),
        api_key="k",
        workspace_selected=True,
    )
    controller = AgentController(settings)
    bridge = ServerBridge(controller)
    try:
        app = create_app(bridge, "tok")
        with TestClient(app) as client:
            bridge.running = True
            denied = client.post("/api/workspace/close", headers={"X-API-Token": "tok"})
            assert denied.status_code == 409
            assert controller.settings.workspace_selected is True
    finally:
        controller.shutdown()
