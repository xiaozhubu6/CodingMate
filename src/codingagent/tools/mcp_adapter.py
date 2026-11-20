"""Adapt an MCP tool definition to the local Tool interface."""

from __future__ import annotations

from typing import Any

from codingagent.engine.mcp_client import McpManager
from codingagent.tools.base import BaseTool, ToolContext, ToolResult


class McpToolAdapter(BaseTool):
    def __init__(self, manager: McpManager, server_name: str, definition: dict[str, Any]):
        self.manager = manager
        self.server_name = server_name
        self.tool_name = str(definition["name"])
        self.name = f"mcp__{server_name}__{self.tool_name}"
        self.description = str(
            definition.get("description") or f"来自 {server_name} 的 MCP 工具"
        )
        schema = definition.get("inputSchema")
        self.input_schema = (
            schema
            if isinstance(schema, dict) and schema.get("type") == "object"
            else {"type": "object", "properties": {}}
        )
        annotations = definition.get("annotations") or {}
        self.read_only = bool(
            isinstance(annotations, dict) and annotations.get("readOnlyHint")
        )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        output, is_error = self.manager.call(self.server_name, self.tool_name, args)
        return ToolResult(output, is_error=is_error)
