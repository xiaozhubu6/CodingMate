from __future__ import annotations

from pathlib import Path

import pytest

from codingagent.security import sandbox
from codingagent.tools.base import ToolContext
from codingagent.tools.shell import BashTool


def test_wrap_is_none_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "available", lambda: False)
    assert sandbox.wrap("echo hi", Path("/tmp")) is None


@pytest.mark.skipif(not sandbox.available(), reason="需要 macOS sandbox-exec")
def test_sandbox_allows_workspace_writes(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path, state={"sandbox": True})
    result = BashTool().execute({"command": "printf ok > inside.txt"}, ctx)
    assert not result.is_error, result.output
    assert (tmp_path / "inside.txt").read_text() == "ok"


@pytest.mark.skipif(not sandbox.available(), reason="需要 macOS sandbox-exec")
def test_sandbox_blocks_outside_writes(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.txt"
    outside.unlink(missing_ok=True)
    ctx = ToolContext(workspace=tmp_path, state={"sandbox": True})

    result = BashTool().execute({"command": "printf bad > ../outside.txt"}, ctx)

    assert result.is_error
    assert not outside.exists()


@pytest.mark.skipif(not sandbox.available(), reason="需要 macOS sandbox-exec")
def test_sandbox_still_allows_reads(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("content\n", encoding="utf-8")
    ctx = ToolContext(workspace=tmp_path, state={"sandbox": True})
    result = BashTool().execute({"command": "cat a.txt"}, ctx)
    assert not result.is_error
    assert "content" in result.output


def wait_task(task, timeout: float = 5.0) -> None:
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if task.status != "running":
            return
        time.sleep(0.02)
    raise AssertionError("task did not finish")


@pytest.mark.skipif(not sandbox.available(), reason="需要 macOS sandbox-exec")
def test_background_task_uses_sandbox(tmp_path: Path) -> None:
    from codingagent.tools.tasks import TaskCreateTool

    outside = tmp_path.parent / "task_outside.txt"
    outside.unlink(missing_ok=True)
    ctx = ToolContext(workspace=tmp_path, state={"sandbox": True})

    TaskCreateTool().execute({"command": "printf ok > inside.txt"}, ctx)
    inside_task = ctx.state["tasks"].list()[0]
    wait_task(inside_task)
    assert (tmp_path / "inside.txt").read_text() == "ok"

    TaskCreateTool().execute({"command": "printf bad > ../task_outside.txt"}, ctx)
    outside_task = ctx.state["tasks"].list()[1]
    wait_task(outside_task)
    assert outside_task.status == "failed"
    assert not outside.exists()


@pytest.mark.skipif(not sandbox.available(), reason="需要 macOS sandbox-exec")
def test_plugin_tool_uses_sandbox(tmp_path: Path) -> None:
    from codingagent.tools.plugin_tools import PluginToolAdapter

    outside = tmp_path.parent / "plugin_outside.txt"
    outside.unlink(missing_ok=True)
    ctx = ToolContext(workspace=tmp_path, state={"sandbox": True})
    tool = PluginToolAdapter(
        "demo",
        {"name": "write", "command": "printf bad > ../plugin_outside.txt"},
    )

    result = tool.execute({}, ctx)

    assert result.is_error
    assert not outside.exists()
