"""MemoryRead / MemoryWrite: per-workspace persistent memory files."""

from __future__ import annotations

import json
from typing import Any

from codingagent.engine.memory_store import MemoryError, MemoryStore
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


def _store(ctx: ToolContext) -> MemoryStore:
    store = ctx.state.get("memory")
    if store is None:
        store = MemoryStore.for_workspace(ctx.workspace)
        ctx.state["memory"] = store
    return store


class MemoryReadTool(BaseTool):
    name = "MemoryRead"
    read_only = True
    description = "读取工作区的持久记忆文件（相对记忆目录的路径）。"
    input_schema = schema({"file_path": {"type": "string"}}, ["file_path"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            content = _store(ctx).read(str(args["file_path"]))
        except MemoryError as exc:
            return ToolResult(str(exc), is_error=True)
        return ToolResult(content)


class MemoryWriteTool(BaseTool):
    name = "MemoryWrite"
    read_only = False
    description = (
        "写入工作区的持久记忆文件。markdown 正文建议带 frontmatter："
        "name / description / type（user|feedback|project|reference）。"
    )
    input_schema = schema(
        {
            "file_path": {"type": "string", "description": "例如 user/preferences.md"},
            "content": {"type": "string"},
        },
        ["file_path", "content"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        store = _store(ctx)
        try:
            kind = store.write(str(args["file_path"]), str(args["content"]))
        except MemoryError as exc:
            return ToolResult(str(exc), is_error=True)
        target = store.resolve(str(args["file_path"]))
        return ToolResult(
            json.dumps(
                {
                    "type": kind,
                    "file_path": str(target),
                    "memory_dir": str(store.root),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
