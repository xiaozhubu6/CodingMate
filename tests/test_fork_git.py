from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from codingagent.app.commands import CommandRegistry
from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.engine.session import Session, SessionStore
from codingagent.models import Message
from codingagent.tools.base import ToolContext
from codingagent.tools.git import (
    GitBlameTool,
    GitDiffTool,
    GitLogTool,
    GitShowTool,
    GitStatusTool,
)


def test_fork_copies_messages_and_marks_origin(tmp_path: Path) -> None:
    original = Session.new(tmp_path)
    original.title = "主会话"
    original.messages = [Message.user_text("one"), Message.user_text("two")]

    forked = original.fork("分支", at=1)

    assert forked.id != original.id
    assert forked.forked_from == original.id
    assert len(forked.messages) == 1
    assert forked.title.endswith("分支")
    forked.messages[0].blocks[0].text = "changed"
    assert original.messages[0].blocks[0].text == "one"


def test_fork_roundtrip_persists_origin(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    original = Session.new(tmp_path)
    store.save(original)
    forked = original.fork()
    store.save(forked)

    loaded = store.load(tmp_path, forked.id)

    assert loaded is not None
    assert loaded.forked_from == original.id


def test_controller_fork_and_rewind(tmp_path: Path) -> None:
    controller = AgentController(
        Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    )
    try:
        controller.session.messages = [Message.user_text("a"), Message.user_text("b")]
        forked = controller.fork_session("试验")
        assert controller.session is forked
        assert len(forked.messages) == 2

        rewound = controller.fork_session("rewind", at=1)
        assert len(rewound.messages) == 1
    finally:
        controller.shutdown()


def test_fork_and_rewind_commands(tmp_path: Path) -> None:
    controller = AgentController(
        Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    )
    try:
        registry = CommandRegistry(controller)
        controller.session.messages = [Message.user_text("a")]
        result = registry.run("/fork demo")
        assert result is not None and result.action == "reload"
        assert registry.run("/rewind").ok is False
        rewound = registry.run("/rewind 0")
        assert rewound is not None and rewound.action == "reload"
        assert controller.session.messages == []
    finally:
        controller.shutdown()


def run(workspace: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=workspace, check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path: Path) -> ToolContext:
    run(tmp_path, "init")
    run(tmp_path, "config", "user.email", "t@example.com")
    run(tmp_path, "config", "user.name", "T")
    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    run(tmp_path, "add", "-A")
    run(tmp_path, "commit", "-m", "first")
    (tmp_path / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    return ToolContext(workspace=tmp_path)


def test_git_status_and_diff(repo: ToolContext) -> None:
    status = GitStatusTool().execute({}, repo)
    assert "a.txt" in status.output

    diff = GitDiffTool().execute({}, repo)
    assert "+two" in diff.output


def test_git_log_show_blame(repo: ToolContext) -> None:
    log = GitLogTool().execute({"limit": 5}, repo)
    assert "first" in log.output

    show = GitShowTool().execute({"ref": "HEAD"}, repo)
    assert "first" in show.output

    blame = GitBlameTool().execute({"path": "a.txt", "start_line": 1, "end_line": 1}, repo)
    assert "one" in blame.output


def test_git_path_escape_is_rejected(repo: ToolContext) -> None:
    result = GitDiffTool().execute({"path": "../outside"}, repo)
    assert result.is_error
