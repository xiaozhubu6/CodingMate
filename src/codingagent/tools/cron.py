"""Cron tools: schedule a prompt to run repeatedly while the app is open."""

from __future__ import annotations

import time
from typing import Any

from codingagent.engine.cron import CronRegistry, MIN_INTERVAL
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


def _registry(ctx: ToolContext) -> CronRegistry | None:
    runner = ctx.state.get("cron_runner")
    if runner is None:
        return None
    registry = ctx.state.get("cron")
    if registry is None:
        registry = CronRegistry(runner)
        ctx.state["cron"] = registry
    return registry


class CronCreateTool(BaseTool):
    name = "CronCreate"
    read_only = False
    description = f"创建一个定时任务：每隔 N 秒用给定提示词跑一轮（最小 {int(MIN_INTERVAL)} 秒）。"
    input_schema = schema(
        {
            "name": {"type": "string"},
            "prompt": {"type": "string"},
            "interval_seconds": {"type": "integer", "description": "最小 10"},
        },
        ["prompt", "interval_seconds"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _registry(ctx)
        if registry is None:
            return ToolResult("当前运行环境不支持定时任务", is_error=True)
        job = registry.add(
            str(args.get("name") or ""),
            str(args["prompt"]),
            float(args["interval_seconds"]),
        )
        return ToolResult(
            f"已创建定时任务 {job.id}（{job.name}），每 {int(job.interval)} 秒运行一次"
        )


class CronListTool(BaseTool):
    name = "CronList"
    read_only = True
    description = "列出定时任务。"
    input_schema = schema({})

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _registry(ctx)
        if registry is None:
            return ToolResult("当前运行环境不支持定时任务", is_error=True)
        jobs = registry.list()
        if not jobs:
            return ToolResult("没有定时任务")
        lines = []
        for job in jobs:
            last = (
                time.strftime("%H:%M:%S", time.localtime(job.last_run))
                if job.last_run
                else "从未"
            )
            lines.append(
                f"{job.id} · {job.name} · 每 {int(job.interval)}s · 上次 {last}"
                + (f" · {job.last_status}" if job.last_status else "")
            )
        return ToolResult("\n".join(lines))


class CronDeleteTool(BaseTool):
    name = "CronDelete"
    read_only = False
    description = "删除一个定时任务。"
    input_schema = schema({"id": {"type": "string"}}, ["id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _registry(ctx)
        if registry is None:
            return ToolResult("当前运行环境不支持定时任务", is_error=True)
        job_id = str(args["id"])
        return (
            ToolResult(f"已删除定时任务 {job_id}")
            if registry.delete(job_id)
            else ToolResult(f"任务不存在：{job_id}", is_error=True)
        )
