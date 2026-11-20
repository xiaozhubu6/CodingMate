"""Background task tools: TaskCreate / TaskGet / TaskList / TaskOutput / TaskStop."""

from __future__ import annotations

import json
from typing import Any

from codingagent.engine.tasks import TaskRegistry
from codingagent.security.bash_check import check_command
from codingagent.security.sandbox import SandboxUnavailable
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


def _registry(ctx: ToolContext) -> TaskRegistry:
    registry = ctx.state.get("tasks")
    if registry is None:
        registry = TaskRegistry()
        ctx.state["tasks"] = registry
    return registry


class TaskCreateTool(BaseTool):
    name = "TaskCreate"
    read_only = False
    description = "在后台启动一个 shell 命令，立即返回任务 id。适合长编译、长测试。"
    input_schema = schema(
        {
            "command": {"type": "string"},
            "timeout": {"type": "integer", "description": "可选，超时秒数"},
        },
        ["command"],
    )

    def validate(self, args: dict[str, Any]) -> str | None:
        return check_command(str(args.get("command", "")))

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        command = str(args["command"])
        timeout = int(args["timeout"]) if args.get("timeout") else None
        try:
            task = _registry(ctx).start(
                command,
                ctx.workspace,
                timeout=timeout,
                sandbox=bool(ctx.state.get("sandbox")),
            )
        except SandboxUnavailable as exc:
            return ToolResult(str(exc), is_error=True)
        except OSError as exc:
            return ToolResult(f"后台任务启动失败：{exc}", is_error=True)
        return ToolResult(
            f"任务 {task.id} 已在后台启动：{command}\n用 TaskOutput 查看输出，TaskStop 终止。"
        )


class TaskGetTool(BaseTool):
    name = "TaskGet"
    read_only = True
    description = "查看一个后台任务的状态。"
    input_schema = schema({"task_id": {"type": "string"}}, ["task_id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        task = _registry(ctx).get(str(args["task_id"]))
        if task is None:
            return ToolResult("任务不存在", is_error=True)
        return ToolResult(json.dumps(task.summary(), ensure_ascii=False, indent=2))


class TaskListTool(BaseTool):
    name = "TaskList"
    read_only = True
    description = "列出本会话的后台任务。"
    input_schema = schema({})

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        tasks = _registry(ctx).list()
        if not tasks:
            return ToolResult("没有后台任务")
        lines = []
        for task in tasks:
            code = "" if task.exit_code is None else f" exit={task.exit_code}"
            lines.append(f"{task.id} [{task.status}]{code} {task.command}")
        return ToolResult("\n".join(lines))


class TaskOutputTool(BaseTool):
    name = "TaskOutput"
    read_only = True
    description = "读取后台任务目前的输出（默认最后 8000 字符）。"
    input_schema = schema(
        {
            "task_id": {"type": "string"},
            "max_chars": {"type": "integer"},
        },
        ["task_id"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        task = _registry(ctx).get(str(args["task_id"]))
        if task is None:
            return ToolResult("任务不存在", is_error=True)
        limit = max(1, min(int(args.get("max_chars") or 8000), 50_000))
        output = task.snapshot(limit)
        header = f"[{task.status}" + (
            f" exit={task.exit_code}]" if task.exit_code is not None else "]"
        )
        return ToolResult(f"{header}\n{output or '(没有输出)'}")


class TaskStopTool(BaseTool):
    name = "TaskStop"
    read_only = False
    description = "终止一个后台任务。"
    input_schema = schema({"task_id": {"type": "string"}}, ["task_id"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        task_id = str(args["task_id"])
        if _registry(ctx).stop(task_id, reason="用户终止"):
            return ToolResult(f"任务 {task_id} 已终止")
        return ToolResult(f"任务 {task_id} 不在运行中或不存在", is_error=True)
