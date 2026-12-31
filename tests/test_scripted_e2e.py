"""Isolated HTTP turn using a scripted provider, no live model."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Iterator

from fastapi.testclient import TestClient

from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.models import ModelEvent, ModelRequest, StopEvent, TextDelta
from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge


class ScriptedProvider:
    name = "scripted"

    def __init__(self, script: list[list[ModelEvent]]):
        self.script = list(script)

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        yield from self.script.pop(0)


def test_scripted_turn_persists_session(tmp_path: Path, monkeypatch) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    (workspace / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    provider = ScriptedProvider(
        [[TextDelta("已读到 hello.py"), StopEvent("end_turn")]]
    )
    monkeypatch.setattr(
        "codingagent.app.controller.build_provider", lambda **_kw: provider
    )
    settings = Settings(
        workspace=str(workspace),
        config_path=str(tmp_path / "config.json"),
        api_key="test-key",
        workspace_selected=True,
        thinking=False,
    )
    controller = AgentController(settings)
    try:
        app = create_app(ServerBridge(controller), "tok")
        with TestClient(app) as client:
            headers = {"X-API-Token": "tok"}
            started = client.post("/api/send", headers=headers, json={"text": "看看 hello.py"})
            assert started.status_code == 200
            deadline = time.time() + 5
            while time.time() < deadline:
                state = client.get("/api/state", headers=headers).json()
                if not state["running"]:
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("回合未在时限内结束")
            history = client.get(
                f"/api/sessions/{state['session_id']}", headers=headers
            ).json()
        texts = [
            block.get("text", "")
            for message in history.get("messages", [])
            for block in message.get("blocks", [])
            if block.get("type") == "text"
        ]
        assert any("hello.py" in text for text in texts)
        session_file = controller.store.session_path(controller.workspace, controller.session.id)
        assert session_file.is_file()
        assert "已读到 hello.py" in session_file.read_text(encoding="utf-8")
    finally:
        controller.shutdown()
