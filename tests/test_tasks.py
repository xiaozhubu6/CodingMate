from __future__ import annotations

import json
import time
from pathlib import Path

from codingagent.tools.base import ToolContext
from codingagent.tools.tasks import (
    RunTaskPacketTool,
    TaskCreateTool,
    TaskGetTool,
    TaskListTool,
    TaskOutputTool,
    TaskStopTool,
    TaskUpdateTool,
)


def wait_for(task, statuses=("completed", "failed", "stopped"), timeout: float = 5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if task.status in statuses:
            return task
        time.sleep(0.02)
    raise AssertionError(f"task stayed {task.status}")


def test_background_task_runs_and_captures_output(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    result = TaskCreateTool().execute({"command": "printf 'hello\\n'"}, ctx)
    assert not result.is_error

    task = ctx.state["tasks"].list()[0]
    wait_for(task)

    output = TaskOutputTool().execute({"task_id": task.id}, ctx)
    assert "hello" in output.output
    assert not output.is_error

    summary = TaskGetTool().execute({"task_id": task.id}, ctx)
    assert '"completed"' in summary.output


def test_task_list_shows_tasks(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    TaskCreateTool().execute({"command": "printf a"}, ctx)
    listing = TaskListTool().execute({}, ctx)
    assert "printf a" in listing.output


def test_task_stop_terminates(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    TaskCreateTool().execute({"command": "sleep 5"}, ctx)
    task = ctx.state["tasks"].list()[0]

    stopped = TaskStopTool().execute({"task_id": task.id}, ctx)

    assert not stopped.is_error
    assert task.status == "stopped"
    assert TaskStopTool().execute({"task_id": task.id}, ctx).is_error


def test_task_create_rejects_dangerous_command(tmp_path: Path) -> None:
    assert TaskCreateTool().validate({"command": "rm -rf /"}) is not None
    assert TaskCreateTool().validate({"command": "ls"}) is None


def test_unknown_task_is_reported(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    assert TaskGetTool().execute({"task_id": "nope"}, ctx).is_error
    assert TaskOutputTool().execute({"task_id": "nope"}, ctx).is_error


def test_task_update_appends_note_and_status(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    TaskCreateTool().execute({"command": "printf a"}, ctx)
    task = ctx.state["tasks"].list()[0]

    result = TaskUpdateTool().execute(
        {"task_id": task.id, "note": "编译通过", "status": "completed"}, ctx
    )

    assert not result.is_error
    stored = ctx.state["tasks"].get(task.id)
    assert stored.status == "completed"
    assert stored.notes[0].text == "编译通过"
    assert stored.summary()["notes"][0]["status"] == "completed"


def test_task_update_unknown_task_is_error(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    result = TaskUpdateTool().execute({"task_id": "nope", "note": "x"}, ctx)
    assert result.is_error


def test_run_task_packet_validates_objective_and_scope() -> None:
    assert RunTaskPacketTool().validate(
        {"objective": "", "scope": "workspace", "command": "ls"}
    )
    assert RunTaskPacketTool().validate(
        {"objective": "x", "scope": "nope", "command": "ls"}
    )
    assert (
        RunTaskPacketTool().validate(
            {"objective": "x", "scope": "module", "command": "rm -rf /"}
        )
        is not None
    )


def test_run_task_packet_starts_scoped_task(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    ctx = ToolContext(workspace=tmp_path)

    result = RunTaskPacketTool().execute(
        {
            "objective": "验证 pkg 模块",
            "scope": "module",
            "command": "printf packet",
            "repo": "pkg",
            "branch": "feature/x",
        },
        ctx,
    )

    assert not result.is_error, result.output
    payload = json.loads(result.output)
    assert payload["scope"] == "module"
    assert payload["cwd"].endswith("pkg")
    task = ctx.state["tasks"].get(payload["task_id"])
    wait_for(task)
    assert "packet" in task.snapshot()
    assert "验证 pkg 模块" in task.notes[0].text


def test_run_task_packet_rejects_path_escape(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    result = RunTaskPacketTool().execute(
        {"objective": "x", "scope": "custom", "command": "ls", "repo": "../outside"},
        ctx,
    )
    assert result.is_error


def test_run_task_packet_missing_dir_is_error(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    result = RunTaskPacketTool().execute(
        {"objective": "x", "scope": "workspace", "command": "ls", "repo": "nope"},
        ctx,
    )
    assert result.is_error
