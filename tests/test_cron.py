from __future__ import annotations

import time
from pathlib import Path

from codingagent.engine.cron import CronRegistry
from codingagent.tools.base import ToolContext
from codingagent.tools.cron import CronCreateTool, CronDeleteTool, CronListTool


def test_registry_runs_due_jobs() -> None:
    runs: list[str] = []
    registry = CronRegistry(lambda job: runs.append(job.name) or "ok", min_interval=0.01, tick=0.01)
    registry.add("demo", "prompt", 0.02)
    try:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not runs:
            time.sleep(0.01)
        assert runs == ["demo"]
    finally:
        registry.stop()


def test_registry_delete_and_stop() -> None:
    registry = CronRegistry(lambda job: "ok", min_interval=0.01, tick=0.01)
    job = registry.add("x", "p", 0.02)
    assert [item.id for item in registry.list()] == [job.id]
    assert registry.delete(job.id)
    assert registry.list() == []
    registry.stop()


def test_cron_tools_create_list_delete(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path, state={"cron_runner": lambda job: "ok"})
    created = CronCreateTool().execute(
        {"name": "demo", "prompt": "检查构建", "interval_seconds": 10}, ctx
    )
    assert not created.is_error

    listing = CronListTool().execute({}, ctx)
    assert "demo" in listing.output

    registry = ctx.state["cron"]
    job_id = registry.list()[0].id
    assert not CronDeleteTool().execute({"id": job_id}, ctx).is_error
    assert CronListTool().execute({}, ctx).output == "没有定时任务"
    registry.stop()


def test_cron_tools_require_runner(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    assert CronCreateTool().execute(
        {"prompt": "x", "interval_seconds": 10}, ctx
    ).is_error
    assert CronListTool().execute({}, ctx).is_error
