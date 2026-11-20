"""ToolSearch: find tools by keyword."""

from __future__ import annotations

import json
from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


class ToolSearchTool(BaseTool):
    name = "ToolSearch"
    read_only = True
    description = "按关键词检索当前可用的工具，返回名称与描述。"
    input_schema = schema(
        {
            "query": {"type": "string"},
            "max_results": {"type": "integer", "description": "默认 5"},
        },
        ["query"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        registry = ctx.tools
        if registry is None:
            return ToolResult("工具注册表不可用", is_error=True)
        query = str(args.get("query", "")).strip().lower()
        limit = max(1, int(args.get("max_results") or 5))
        scored: list[tuple[int, Any]] = []
        for tool in registry.all():
            haystack = f"{tool.name} {tool.description}".lower()
            if not query:
                score = 0
            else:
                score = haystack.count(query) * 10 + len(
                    set(query.split()) & set(haystack.split())
                )
            if query and score == 0:
                continue
            scored.append((score, tool))
        scored.sort(key=lambda item: item[0], reverse=True)
        hits = [
            {
                "name": tool.name,
                "description": tool.description,
                "read_only": tool.read_only,
            }
            for _, tool in scored[:limit]
        ]
        if not hits:
            return ToolResult("没有匹配的工具")
        return ToolResult(json.dumps(hits, ensure_ascii=False, indent=2))
