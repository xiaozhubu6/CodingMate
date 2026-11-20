from __future__ import annotations

import time
from pathlib import Path

from codingagent.tools.base import ToolContext
from codingagent.tools.tasks import (
    TaskCreateTool,
    TaskGetTool,
    TaskListTool,
    TaskOutputTool,
    TaskStopTool,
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
