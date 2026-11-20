"""Git tools for the model: status, diff, log, show, blame."""

from __future__ import annotations

import subprocess
from typing import Any

from codingagent.security.path_scope import PathEscape, display_path, resolve_in_workspace
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema, truncate


def _git(ctx: ToolContext, args: list[str], timeout: int = 60) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=ctx.workspace,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return False, "找不到 git 命令"
    except subprocess.TimeoutExpired:
        return False, "git 命令超时"
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, output or "(无输出)"


def _relative(ctx: ToolContext, raw: str) -> str:
    path = resolve_in_workspace(ctx.workspace, raw)
    return display_path(ctx.workspace, path)


class GitStatusTool(BaseTool):
    name = "GitStatus"
    read_only = True
    description = "查看工作区 git 状态（短格式）。"
    input_schema = schema({"path": {"type": "string"}})

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        command = ["status", "--short"]
        if args.get("path"):
            try:
                command.extend(["--", _relative(ctx, str(args["path"]))])
            except PathEscape as exc:
                return ToolResult(str(exc), is_error=True)
        ok, output = _git(ctx, command)
        return ToolResult(truncate(output), is_error=not ok)


class GitDiffTool(BaseTool):
    name = "GitDiff"
    read_only = True
    description = "查看 git diff。可限定路径、暂存区或基线 ref。"
    input_schema = schema(
        {
            "path": {"type": "string"},
            "staged": {"type": "boolean", "description": "只看已暂存的改动"},
            "base": {"type": "string", "description": "例如 main 或 HEAD~1"},
        }
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        command = ["diff"]
        if args.get("staged"):
            command.append("--staged")
        if args.get("base"):
            command.append(str(args["base"]))
        if args.get("path"):
            try:
                command.extend(["--", _relative(ctx, str(args["path"]))])
            except PathEscape as exc:
                return ToolResult(str(exc), is_error=True)
        ok, output = _git(ctx, command)
        return ToolResult(truncate(output), is_error=not ok)


class GitLogTool(BaseTool):
    name = "GitLog"
    read_only = True
    description = "查看提交历史（oneline）。"
    input_schema = schema(
        {
            "limit": {"type": "integer", "description": "默认 20"},
            "path": {"type": "string"},
        }
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        limit = max(1, min(int(args.get("limit") or 20), 200))
        command = ["log", "--oneline", f"-{limit}"]
        if args.get("path"):
            try:
                command.extend(["--", _relative(ctx, str(args["path"]))])
            except PathEscape as exc:
                return ToolResult(str(exc), is_error=True)
        ok, output = _git(ctx, command)
        return ToolResult(truncate(output), is_error=not ok)


class GitShowTool(BaseTool):
    name = "GitShow"
    read_only = True
    description = "查看某个提交的详情（含 patch）。"
    input_schema = schema(
        {"ref": {"type": "string", "description": "例如 HEAD、HEAD~2、commit sha"}},
        ["ref"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        ok, output = _git(ctx, ["show", "--stat", "--patch", str(args["ref"])])
        return ToolResult(truncate(output), is_error=not ok)


class GitBlameTool(BaseTool):
    name = "GitBlame"
    read_only = True
    description = "查看文件的逐行 blame。"
    input_schema = schema(
        {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
        },
        ["path"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            relative = _relative(ctx, str(args["path"]))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        command = ["blame"]
        start = args.get("start_line")
        end = args.get("end_line") or start
        if start:
            command.extend(["-L", f"{int(start)},{int(end)}"])
        command.extend(["--", relative])
        ok, output = _git(ctx, command)
        return ToolResult(truncate(output), is_error=not ok)
