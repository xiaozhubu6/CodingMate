"""Background task tools: TaskCreate / TaskGet / TaskList / TaskOutput / TaskStop / TaskUpdate / RunTaskPacket."""

from __future__ import annotations

import json
from typing import Any

from codingagent.engine.tasks import TaskRegistry
from codingagent.security.bash_check import check_command
from codingagent.security.path_scope import PathEscape, resolve_in_workspace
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


class TaskUpdateTool(BaseTool):
    name = "TaskUpdate"
    read_only = False
    description = "给后台任务追加进度说明，可选地把状态标记为 running/completed/failed/stopped。"
    input_schema = schema(
        {
            "task_id": {"type": "string"},
            "note": {"type": "string", "description": "进度说明"},
            "status": {
                "type": "string",
                "enum": ["running", "completed", "failed", "stopped"],
            },
        },
        ["task_id", "note"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        status = str(args.get("status") or "")
        if status and status not in ("running", "completed", "failed", "stopped"):
            return ToolResult(f"未知状态：{status}", is_error=True)
        task = _registry(ctx).update(
            str(args["task_id"]), str(args["note"]), status=status
        )
        if task is None:
            return ToolResult("任务不存在", is_error=True)
        return ToolResult(json.dumps(task.summary(), ensure_ascii=False, indent=2))


TASK_SCOPES = ("workspace", "module", "single_file", "custom")


class RunTaskPacketTool(BaseTool):
    name = "RunTaskPacket"
    read_only = False
    description = (
        "按结构化任务包在后台启动命令：校验 objective/scope/worktree，"
        "返回任务 id。scope 决定允许的工作目录边界。"
    )
    input_schema = schema(
        {
            "objective": {"type": "string", "description": "任务目标"},
            "scope": {"type": "string", "enum": list(TASK_SCOPES)},
            "command": {"type": "string", "description": "要在后台执行的命令"},
            "repo": {"type": "string", "description": "相对工作区的仓库目录，默认 ."},
            "worktree": {"type": "string", "description": "相对 repo 的 git worktree 子目录"},
            "branch": {"type": "string"},
            "timeout": {"type": "integer"},
        },
        ["objective", "scope", "command"],
    )

    def validate(self, args: dict[str, Any]) -> str | None:
        if not str(args.get("objective", "")).strip():
            return "任务包缺少 objective"
        if args.get("scope") not in TASK_SCOPES:
            return f"scope 必须是 {TASK_SCOPES} 之一"
        return check_command(str(args.get("command", "")))

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        repo = str(args.get("repo") or ".")
        try:
            cwd = resolve_in_workspace(ctx.workspace, repo)
            if args.get("worktree"):
                cwd = resolve_in_workspace(cwd, str(args["worktree"]))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        if not cwd.is_dir():
            return ToolResult(f"工作目录不存在：{cwd}", is_error=True)

        registry = _registry(ctx)
        timeout = int(args["timeout"]) if args.get("timeout") else None
        try:
            task = registry.start(
                str(args["command"]),
                cwd,
                timeout=timeout,
                sandbox=bool(ctx.state.get("sandbox")),
            )
        except SandboxUnavailable as exc:
            return ToolResult(str(exc), is_error=True)
        except OSError as exc:
            return ToolResult(f"后台任务启动失败：{exc}", is_error=True)

        registry.update(
            task.id,
            f"任务包：[{args['scope']}] {args['objective'].strip()}"
            + (f"（branch={args['branch']}）" if args.get("branch") else ""),
        )
        return ToolResult(
            json.dumps(
                {
                    "task_id": task.id,
                    "objective": args["objective"],
                    "scope": args["scope"],
                    "cwd": str(cwd),
                    "branch": args.get("branch") or "",
                    "status": task.status,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
