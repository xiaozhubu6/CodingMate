"""Worker and team tools."""

from __future__ import annotations

import json
from typing import Any

from codingagent.engine.tasks import TaskRegistry
from codingagent.engine.workers import TeamRegistry, WorkerRegistry
from codingagent.security.path_scope import PathEscape, resolve_in_workspace
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


def _workers(ctx: ToolContext) -> WorkerRegistry | None:
    runner = ctx.state.get("worker_runner")
    if runner is None:
        return None
    registry = ctx.state.get("workers")
    if registry is None:
        registry = WorkerRegistry(runner)
        ctx.state["workers"] = registry
    return registry


def _teams(ctx: ToolContext) -> TeamRegistry:
    registry = ctx.state.get("teams")
    if registry is None:
        registry = TeamRegistry()
        ctx.state["teams"] = registry
    return registry


def _tasks(ctx: ToolContext) -> TaskRegistry | None:
    return ctx.state.get("tasks")


def _snapshot(worker) -> ToolResult:
    return ToolResult(json.dumps(worker.snapshot(), ensure_ascii=False, indent=2))


def _worker_or_error(registry: WorkerRegistry | None, worker_id: str):
    if registry is None:
        return None, ToolResult("当前运行环境不支持 worker", is_error=True)
    worker = registry.get(worker_id)
    if worker is None:
        return None, ToolResult(f"worker 不存在：{worker_id}", is_error=True)
    return worker, None


class WorkerCreateTool(BaseTool):
    name = "WorkerCreate"
    read_only = False
    description = "在工作区内创建一个后台 worker（独立 agent 会话），先建立信任再对话。"
    input_schema = schema(
        {
            "cwd": {"type": "string", "description": "相对工作区的目录，默认 ."},
            "trusted_roots": {
                "type": "array",
                "items": {"type": "string"},
                "description": "可信根目录（相对工作区）；默认就是 cwd",
            },
            "auto_recover": {"type": "boolean", "description": "失败后自动重试一次"},
        }
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        if registry is None:
            return ToolResult("当前运行环境不支持 worker", is_error=True)
        try:
            cwd = resolve_in_workspace(ctx.workspace, str(args.get("cwd") or "."))
            roots = [
                resolve_in_workspace(ctx.workspace, str(root))
                for root in (args.get("trusted_roots") or [])
            ]
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        if not cwd.is_dir():
            return ToolResult(f"不是目录：{args.get('cwd')}", is_error=True)
        worker = registry.create(
            cwd,
            trusted_roots=roots or [cwd],
            auto_recover=bool(args.get("auto_recover")),
        )
        return _snapshot(worker)


class WorkerGetTool(BaseTool):
    name = "WorkerGet"
    read_only = True
    description = "查看 worker 的状态。"
    input_schema = schema({"worker_id": {"type": "string"}}, ["worker_id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        worker, error = _worker_or_error(_workers(ctx), str(args["worker_id"]))
        if error:
            return error
        return _snapshot(worker)


class WorkerObserveTool(BaseTool):
    name = "WorkerObserve"
    read_only = True
    description = "把终端屏幕文本交给 worker，用于识别信任提示、就绪状态或提示丢失。"
    input_schema = schema(
        {"worker_id": {"type": "string"}, "screen_text": {"type": "string"}},
        ["worker_id", "screen_text"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        worker, error = _worker_or_error(registry, str(args["worker_id"]))
        if error:
            return error
        return _snapshot(registry.observe(worker.id, str(args["screen_text"])))


class WorkerResolveTrustTool(BaseTool):
    name = "WorkerResolveTrust"
    read_only = True
    description = "在可信根内解析 worker 的信任状态。"
    input_schema = schema({"worker_id": {"type": "string"}}, ["worker_id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        worker, error = _worker_or_error(registry, str(args["worker_id"]))
        if error:
            return error
        try:
            return _snapshot(registry.resolve_trust(worker.id))
        except ValueError as exc:
            return ToolResult(str(exc), is_error=True)


class WorkerAwaitReadyTool(BaseTool):
    name = "WorkerAwaitReady"
    read_only = True
    description = "等待 worker 进入就绪状态。"
    input_schema = schema(
        {"worker_id": {"type": "string"}, "timeout": {"type": "integer"}},
        ["worker_id"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        worker, error = _worker_or_error(registry, str(args["worker_id"]))
        if error:
            return error
        timeout = max(1, min(int(args.get("timeout") or 30), 120))
        return _snapshot(registry.await_ready(worker.id, timeout=timeout))


class WorkerSendPromptTool(BaseTool):
    name = "WorkerSendPrompt"
    read_only = False
    description = "给已就绪的 worker 发一条提示，后台执行。"
    input_schema = schema(
        {"worker_id": {"type": "string"}, "prompt": {"type": "string"}},
        ["worker_id", "prompt"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        worker, error = _worker_or_error(registry, str(args["worker_id"]))
        if error:
            return error
        try:
            return _snapshot(registry.send_prompt(worker.id, str(args["prompt"])))
        except ValueError as exc:
            return ToolResult(str(exc), is_error=True)


class WorkerRestartTool(BaseTool):
    name = "WorkerRestart"
    read_only = False
    description = "重启 worker，回到就绪状态。"
    input_schema = schema({"worker_id": {"type": "string"}}, ["worker_id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        worker, error = _worker_or_error(registry, str(args["worker_id"]))
        if error:
            return error
        return _snapshot(registry.restart(worker.id))


class WorkerTerminateTool(BaseTool):
    name = "WorkerTerminate"
    read_only = False
    description = "终止 worker。"
    input_schema = schema({"worker_id": {"type": "string"}}, ["worker_id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        worker, error = _worker_or_error(registry, str(args["worker_id"]))
        if error:
            return error
        return _snapshot(registry.terminate(worker.id))


class WorkerObserveCompletionTool(BaseTool):
    name = "WorkerObserveCompletion"
    read_only = True
    description = "记录 worker 的完成原因与输出 token 数。"
    input_schema = schema(
        {
            "worker_id": {"type": "string"},
            "finish_reason": {"type": "string"},
            "tokens_output": {"type": "integer"},
        },
        ["worker_id", "finish_reason"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = _workers(ctx)
        worker, error = _worker_or_error(registry, str(args["worker_id"]))
        if error:
            return error
        return _snapshot(
            registry.observe_completion(
                worker.id,
                str(args["finish_reason"]),
                int(args.get("tokens_output") or 0),
            )
        )


class TeamCreateTool(BaseTool):
    name = "TeamCreate"
    read_only = False
    description = "把若干后台任务编成一个 team。"
    input_schema = schema(
        {
            "name": {"type": "string"},
            "task_ids": {"type": "array", "items": {"type": "string"}},
        },
        ["name", "task_ids"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        task_ids = [str(item) for item in args.get("task_ids") or []]
        if not task_ids:
            return ToolResult("task_ids 不能为空", is_error=True)
        tasks = _tasks(ctx)
        missing = (
            [task_id for task_id in task_ids if tasks is None or tasks.get(task_id) is None]
            if tasks is not None
            else task_ids
        )
        if missing:
            return ToolResult(f"任务不存在：{', '.join(missing)}", is_error=True)
        team = _teams(ctx).create(str(args["name"]), task_ids)
        for task_id in task_ids:
            tasks.get(task_id).team_id = team.id
        return ToolResult(json.dumps(team.snapshot(), ensure_ascii=False, indent=2))


class TeamDeleteTool(BaseTool):
    name = "TeamDelete"
    read_only = False
    description = "删除一个 team。"
    input_schema = schema({"team_id": {"type": "string"}}, ["team_id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        team = _teams(ctx).delete(str(args["team_id"]))
        if team is None:
            return ToolResult(f"team 不存在：{args['team_id']}", is_error=True)
        return ToolResult(json.dumps(team.snapshot(), ensure_ascii=False, indent=2))
