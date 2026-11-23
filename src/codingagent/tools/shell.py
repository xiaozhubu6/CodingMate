"""Bash tool.

shortcut: shell=True with a deny-list, not a sandbox. Fine for a local
single-user desktop agent; replace with a real sandbox before exposing this to
untrusted users.
"""

from __future__ import annotations

import subprocess
from typing import Any

from codingagent.security.bash_check import check_command, review_command
from codingagent.security.sandbox import SandboxUnavailable, prepare
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema, truncate

MAX_TIMEOUT = 600


class BashTool(BaseTool):
    name = "Bash"
    read_only = False
    description = "在工作区内执行 shell 命令，返回标准输出和标准错误，以及退出码。"
    input_schema = schema(
        {
            "command": {"type": "string", "description": "要执行的命令"},
            "timeout": {
                "type": "integer",
                "description": f"超时秒数，默认 120，最大 {MAX_TIMEOUT}",
            },
        },
        ["command"],
    )

    def validate(self, args: dict[str, Any]) -> str | None:
        return check_command(str(args.get("command", "")))

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        command = str(args["command"])
        timeout = min(int(args.get("timeout") or 120), MAX_TIMEOUT)
        if ctx.stopped():
            return ToolResult("已被用户中断", is_error=True)

        review = review_command(command)
        for warning in review.warnings:
            if ctx.notify is not None:
                ctx.notify(f"命令风险提示：{warning}")

        sandboxed = bool(ctx.state.get("sandbox"))
        try:
            argv, use_shell = prepare(command, ctx.workspace, sandboxed)
        except SandboxUnavailable as exc:
            return ToolResult(str(exc), is_error=True)

        try:
            proc = subprocess.run(
                argv,
                shell=use_shell,
                cwd=ctx.workspace,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(f"命令超时（>{timeout}s）：{command}", is_error=True)
        except OSError as exc:
            return ToolResult(f"命令无法执行：{exc}", is_error=True)

        parts = []
        if review.warnings:
            parts.append("[风险提示] " + "；".join(review.warnings))
        if proc.stdout.strip():
            parts.append(proc.stdout.rstrip())
        if proc.stderr.strip():
            parts.append(f"[stderr]\n{proc.stderr.rstrip()}")
        parts.append(f"[exit {proc.returncode}]")
        return ToolResult(
            truncate("\n".join(parts)), is_error=proc.returncode != 0
        )
