"""File system tools: Read, Write, Edit, Glob, Grep."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from codingagent.app.skip_dirs import SKIP_DIR_NAMES, is_skipped_path
from codingagent.security.path_scope import PathEscape, display_path, resolve_in_workspace
from codingagent.tools.base import (
    BaseTool,
    ToolContext,
    ToolResult,
    atomic_write,
    schema,
    truncate,
)
from codingagent.tools.diff import unified_diff

MAX_READ_CHARS = 400_000
MAX_MATCHES = 200


def _iter_workspace_files(base: Path):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIR_NAMES]
        for filename in filenames:
            yield Path(dirpath) / filename


def _compile_glob(pattern: str) -> re.Pattern[str]:
    pattern = pattern.replace("\\", "/")
    parts = ["^"]
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            parts.append("(?:.*/)?")
            index += 3
        elif pattern.startswith("**", index):
            parts.append(".*")
            index += 2
        elif pattern[index] == "*":
            parts.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(pattern[index]))
            index += 1
    parts.append("$")
    return re.compile("".join(parts))


def _glob_match(base: Path, path: Path, pattern: str, compiled: re.Pattern[str] | None = None) -> bool:
    rel = path.relative_to(base).as_posix()
    regex = compiled or _compile_glob(pattern)
    return bool(regex.match(rel))


def _resolve(ctx: ToolContext, raw: str) -> Path:
    return resolve_in_workspace(ctx.workspace, raw)


class ReadTool(BaseTool):
    name = "Read"
    read_only = True
    description = (
        "读取工作区内的文本文件。返回带行号的内容；可用 offset/limit 读取片段。"
    )
    input_schema = schema(
        {
            "path": {"type": "string", "description": "相对工作区的路径"},
            "offset": {"type": "integer", "description": "起始行（从 1 开始）"},
            "limit": {"type": "integer", "description": "最多读取行数"},
        },
        ["path"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            path = _resolve(ctx, str(args["path"]))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        if not path.exists():
            return ToolResult(f"文件不存在：{args['path']}", is_error=True)
        if path.is_dir():
            return ToolResult(f"这是一个目录，不是文件：{args['path']}", is_error=True)
        raw = path.read_bytes()
        if b"\x00" in raw[:8192]:
            return ToolResult(f"二进制文件，拒绝读取：{args['path']}", is_error=True)
        text = raw.decode("utf-8", "replace")
        if len(text) > MAX_READ_CHARS:
            text = text[:MAX_READ_CHARS]
            suffix = f"\n…[文件超过 {MAX_READ_CHARS} 字符，已截断]"
        else:
            suffix = ""
        lines = text.splitlines()
        offset = max(1, int(args.get("offset") or 1))
        limit = int(args.get("limit") or 2000)
        selected = lines[offset - 1 : offset - 1 + limit]
        numbered = "\n".join(
            f"{offset + i:6d}\t{line}" for i, line in enumerate(selected)
        )
        return ToolResult(numbered + suffix)


class WriteTool(BaseTool):
    name = "Write"
    read_only = False
    description = "写入或覆盖工作区内的文件。会自动创建父目录。"
    input_schema = schema(
        {
            "path": {"type": "string", "description": "相对工作区的路径"},
            "content": {"type": "string", "description": "完整文件内容"},
        },
        ["path", "content"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            path = _resolve(ctx, str(args["path"]))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        content = str(args["content"])
        existed = path.exists()
        old = path.read_text(encoding="utf-8", errors="replace") if existed else ""
        atomic_write(path, content)
        action = "已覆盖" if existed else "已创建"
        relative = display_path(ctx.workspace, path)
        output = f"{action} {relative}（{len(content)} 字符）"
        diff = unified_diff(old, content, relative)
        if diff:
            output += f"\n\n```diff\n{diff}```"
        return ToolResult(output)


class EditTool(BaseTool):
    name = "Edit"
    read_only = False
    description = (
        "精确替换文件中的一段文本。old_string 必须唯一匹配，除非 replace_all 为真。"
    )
    input_schema = schema(
        {
            "path": {"type": "string", "description": "相对工作区的路径"},
            "old_string": {"type": "string", "description": "要被替换的原文"},
            "new_string": {"type": "string", "description": "替换后的文本"},
            "replace_all": {"type": "boolean", "description": "替换所有匹配"},
        },
        ["path", "old_string", "new_string"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            path = _resolve(ctx, str(args["path"]))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        if not path.exists():
            return ToolResult(f"文件不存在：{args['path']}", is_error=True)
        old = str(args["old_string"])
        new = str(args["new_string"])
        if not old:
            return ToolResult("old_string 不能为空", is_error=True)
        text = path.read_text(encoding="utf-8", errors="replace")
        count = text.count(old)
        if count == 0:
            return ToolResult("未找到要替换的文本", is_error=True)
        if count > 1 and not args.get("replace_all"):
            return ToolResult(
                f"old_string 匹配到 {count} 处；请提供更精确的上下文，或设置 replace_all",
                is_error=True,
            )
        updated = text.replace(old, new) if args.get("replace_all") else text.replace(old, new, 1)
        atomic_write(path, updated)
        replaced = count if args.get("replace_all") else 1
        relative = display_path(ctx.workspace, path)
        output = f"已修改 {relative}（替换 {replaced} 处）"
        diff = unified_diff(text, updated, relative)
        if diff:
            output += f"\n\n```diff\n{diff}```"
        return ToolResult(output)


class GlobTool(BaseTool):
    name = "Glob"
    read_only = True
    description = "按 glob 模式查找文件，按修改时间从新到旧返回相对路径。"
    input_schema = schema(
        {
            "pattern": {"type": "string", "description": "例如 **/*.py"},
            "path": {"type": "string", "description": "搜索起始目录，默认工作区"},
        },
        ["pattern"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            base = _resolve(ctx, str(args.get("path") or "."))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        if not base.is_dir():
            return ToolResult(f"不是目录：{args.get('path')}", is_error=True)
        pattern = str(args["pattern"])
        try:
            compiled = _compile_glob(pattern)
            matches = [
                path
                for path in _iter_workspace_files(base)
                if _glob_match(base, path, pattern, compiled)
            ]
        except (ValueError, OSError, re.error) as exc:
            return ToolResult(f"glob 模式无效：{exc}", is_error=True)
        matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        total = len(matches)
        shown = matches[:MAX_MATCHES]
        body = "\n".join(display_path(ctx.workspace, p) for p in shown)
        if total > len(shown):
            body += f"\n…[共 {total} 个文件，仅显示前 {len(shown)} 个]"
        return ToolResult(body or "没有匹配的文件")


class GrepTool(BaseTool):
    name = "Grep"
    read_only = True
    description = "在工作区内按正则搜索文本，返回 file:line: 内容。优先使用 ripgrep。"
    input_schema = schema(
        {
            "pattern": {"type": "string", "description": "正则表达式"},
            "path": {"type": "string", "description": "搜索路径，默认工作区"},
            "glob": {"type": "string", "description": "文件过滤，例如 *.py"},
            "ignore_case": {"type": "boolean", "description": "忽略大小写"},
        },
        ["pattern"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            base = _resolve(ctx, str(args.get("path") or "."))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        pattern = str(args["pattern"])
        try:
            compiled = re.compile(pattern, re.IGNORECASE if args.get("ignore_case") else 0)
        except re.error as exc:
            return ToolResult(f"正则表达式无效：{exc}", is_error=True)

        if shutil.which("rg"):
            return self._via_ripgrep(base, pattern, args, ctx)

        results: list[str] = []
        files = [base] if base.is_file() else sorted(_iter_workspace_files(base))
        glob_filter = str(args["glob"]) if args.get("glob") else ""
        compiled_glob = _compile_glob(glob_filter) if glob_filter else None
        glob_base = base if base.is_dir() else base.parent
        for path in files:
            if ctx.stopped() or len(results) >= MAX_MATCHES:
                break
            if not path.is_file():
                continue
            if is_skipped_path(path, glob_base):
                continue
            if compiled_glob is not None and not _glob_match(glob_base, path, glob_filter, compiled_glob):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if compiled.search(line):
                    results.append(f"{display_path(ctx.workspace, path)}:{number}: {line}")
                    if len(results) >= MAX_MATCHES:
                        break
        return ToolResult("\n".join(results) or "没有匹配")

    def _via_ripgrep(
        self, base: Path, pattern: str, args: dict[str, Any], ctx: ToolContext
    ) -> ToolResult:
        command = ["rg", "--line-number", "--no-heading", "--color", "never"]
        if args.get("ignore_case"):
            command.append("--ignore-case")
        if args.get("glob"):
            command.extend(["--glob", str(args["glob"])])
        for name in sorted(SKIP_DIR_NAMES):
            command.extend(
                ["--glob", f"!{name}", "--glob", f"!{name}/**", "--glob", f"!**/{name}/**"]
            )
        command.extend(["--", pattern, str(base)])
        try:
            proc = subprocess.run(
                command, capture_output=True, text=True, timeout=30, cwd=ctx.workspace
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return ToolResult(f"ripgrep 执行失败：{exc}", is_error=True)
        if proc.returncode not in (0, 1):
            return ToolResult(proc.stderr.strip() or "ripgrep 执行失败", is_error=True)
        lines = proc.stdout.splitlines()

        def relative(line: str) -> str:
            path_part, sep, rest = line.partition(":")
            if not sep:
                return line
            return f"{display_path(ctx.workspace, Path(path_part))}:{rest}"

        shown = [relative(line) for line in lines[:MAX_MATCHES]]
        body = "\n".join(shown)
        if len(lines) > MAX_MATCHES:
            body += f"\n…[共 {len(lines)} 条匹配，已截断]"
        return ToolResult(truncate(body) or "没有匹配")
