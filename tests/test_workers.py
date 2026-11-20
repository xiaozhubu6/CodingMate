from __future__ import annotations

import time
from pathlib import Path

import pytest

from codingagent.engine.tasks import Task
from codingagent.engine.workers import (
    WorkerRegistry,
    recipe_for,
)
from codingagent.tools.base import ToolContext
from codingagent.tools.workers import (
    TeamCreateTool,
    TeamDeleteTool,
    WorkerCreateTool,
    WorkerGetTool,
    WorkerObserveTool,
    WorkerResolveTrustTool,
    WorkerSendPromptTool,
)


def wait_until(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition not reached")


def test_trusted_worker_starts_ready(tmp_path: Path) -> None:
    registry = WorkerRegistry(lambda worker, prompt, cancel: ("end_turn", 1, "ok"))
    worker = registry.create(tmp_path, trusted_roots=[tmp_path])
    assert worker.state == "ready"
    assert worker.trusted


def test_untrusted_worker_requires_trust(tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    registry = WorkerRegistry(lambda worker, prompt, cancel: ("end_turn", 1, "ok"))
    worker = registry.create(tmp_path, trusted_roots=[other])

    assert worker.state == "trust_required"
    with pytest.raises(ValueError):
        registry.resolve_trust(worker.id)


def test_observe_detects_trust_prompt(tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    registry = WorkerRegistry(lambda worker, prompt, cancel: ("end_turn", 1, "ok"))
    worker = registry.create(tmp_path, trusted_roots=[other])

    observed = registry.observe(worker.id, "Do you trust the files in this folder?")

    assert observed.state == "trust_required"


def test_send_prompt_runs_and_completes(tmp_path: Path) -> None:
    registry = WorkerRegistry(lambda worker, prompt, cancel: ("end_turn", 12, "done"))
    worker = registry.create(tmp_path, trusted_roots=[tmp_path])

    registry.send_prompt(worker.id, "hello")
    wait_until(lambda: worker.state == "completed")

    assert worker.finish_reason == "end_turn"
    assert worker.tokens_output == 12
    assert worker.last_output == "done"
    assert worker.attempts == 1


def test_auto_recovery_retries_once(tmp_path: Path) -> None:
    calls = {"n": 0}

    def runner(worker, prompt, cancel):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("provider down")
        return ("end_turn", 3, "recovered")

    registry = WorkerRegistry(runner)
    worker = registry.create(tmp_path, trusted_roots=[tmp_path], auto_recover=True)

    registry.send_prompt(worker.id, "hello")
    wait_until(lambda: worker.state == "completed")

    assert calls["n"] == 2
    assert worker.attempts == 2
    assert worker.last_output == "recovered"


def test_restart_and_terminate(tmp_path: Path) -> None:
    registry = WorkerRegistry(lambda worker, prompt, cancel: ("end_turn", 1, "ok"))
    worker = registry.create(tmp_path, trusted_roots=[tmp_path])

    registry.send_prompt(worker.id, "x")
    wait_until(lambda: worker.state == "completed")

    restarted = registry.restart(worker.id)
    assert restarted.state == "ready"

    terminated = registry.terminate(worker.id)
    assert terminated.state == "terminated"


def test_recovery_recipes_are_defined() -> None:
    assert recipe_for("prompt_misdelivery")["automatic"] is True
    assert recipe_for("trust_prompt_unresolved")["automatic"] is False
    assert recipe_for("unknown")["action"] == "escalate"


def test_worker_tools_end_to_end(tmp_path: Path) -> None:
    def runner(worker, prompt, cancel):
        return ("end_turn", 2, f"echo:{prompt}")

    ctx = ToolContext(workspace=tmp_path, state={"worker_runner": runner})

    created = WorkerCreateTool().execute({}, ctx)
    assert not created.is_error
    worker_id = ctx.state["workers"].list()[0].id

    sent = WorkerSendPromptTool().execute(
        {"worker_id": worker_id, "prompt": "hi"}, ctx
    )
    assert not sent.is_error
    wait_until(lambda: ctx.state["workers"].get(worker_id).state == "completed")

    got = WorkerGetTool().execute({"worker_id": worker_id}, ctx)
    assert "echo:hi" in got.output


def test_untrusted_worker_tool_rejects_prompt(tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    ctx = ToolContext(
        workspace=tmp_path,
        state={"worker_runner": lambda worker, prompt, cancel: ("end_turn", 1, "ok")},
    )
    created = WorkerCreateTool().execute(
        {"cwd": ".", "trusted_roots": ["other"]}, ctx
    )
    assert not created.is_error
    worker_id = ctx.state["workers"].list()[0].id

    sent = WorkerSendPromptTool().execute(
        {"worker_id": worker_id, "prompt": "hi"}, ctx
    )
    assert sent.is_error
    assert WorkerResolveTrustTool().execute({"worker_id": worker_id}, ctx).is_error


def test_team_create_and_delete(tmp_path: Path) -> None:
    from codingagent.engine.tasks import TaskRegistry

    tasks = TaskRegistry()
    tasks._tasks["t1"] = Task(id="t1", command="x")
    ctx = ToolContext(workspace=tmp_path, state={"tasks": tasks})

    created = TeamCreateTool().execute({"name": "demo", "task_ids": ["t1"]}, ctx)
    assert not created.is_error
    team_id = ctx.state["teams"].list()[0].id
    assert tasks.get("t1").team_id == team_id

    deleted = TeamDeleteTool().execute({"team_id": team_id}, ctx)
    assert not deleted.is_error
    assert ctx.state["teams"].list() == []
