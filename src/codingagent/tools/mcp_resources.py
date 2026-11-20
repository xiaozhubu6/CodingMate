"""MCP resources and prompts, exposed as tools."""

from __future__ import annotations

from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


def _manager(ctx: ToolContext) -> Any:
    return ctx.state.get("mcp")


class McpListResourcesTool(BaseTool):
    name = "McpListResources"
    read_only = True
    description = "列出 MCP 服务器提供的资源。"
    input_schema = schema({"server": {"type": "string", "description": "可选，服务器名"}})

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        manager = _manager(ctx)
        if manager is None:
            return ToolResult("没有已连接的 MCP 服务器", is_error=True)
        text = manager.request_json(
            "resources/list", {}, str(args.get("server") or "")
        )
        return ToolResult(text, is_error=text.startswith("MCP") or text.startswith("没有"))


class McpReadResourceTool(BaseTool):
    name = "McpReadResource"
    read_only = True
    description = "读取一个 MCP 资源（URI）。"
    input_schema = schema(
        {
            "server": {"type": "string"},
            "uri": {"type": "string"},
        },
        ["uri"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        manager = _manager(ctx)
        if manager is None:
            return ToolResult("没有已连接的 MCP 服务器", is_error=True)
        text = manager.request_json(
            "resources/read",
            {"uri": str(args["uri"])},
            str(args.get("server") or ""),
        )
        return ToolResult(text, is_error=text.startswith("MCP") or text.startswith("没有"))


class McpListPromptsTool(BaseTool):
    name = "McpListPrompts"
    read_only = True
    description = "列出 MCP 服务器提供的提示模板。"
    input_schema = schema({"server": {"type": "string"}})

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        manager = _manager(ctx)
        if manager is None:
            return ToolResult("没有已连接的 MCP 服务器", is_error=True)
        text = manager.request_json(
            "prompts/list", {}, str(args.get("server") or "")
        )
        return ToolResult(text, is_error=text.startswith("MCP") or text.startswith("没有"))


class McpGetPromptTool(BaseTool):
    name = "McpGetPrompt"
    read_only = True
    description = "获取一个 MCP 提示模板的渲染结果。"
    input_schema = schema(
        {
            "server": {"type": "string"},
            "name": {"type": "string"},
            "arguments": {"type": "object", "additionalProperties": {"type": "string"}},
        },
        ["name"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        manager = _manager(ctx)
        if manager is None:
            return ToolResult("没有已连接的 MCP 服务器", is_error=True)
        text = manager.request_json(
            "prompts/get",
            {
                "name": str(args["name"]),
                "arguments": args.get("arguments") or {},
            },
            str(args.get("server") or ""),
        )
        return ToolResult(text, is_error=text.startswith("MCP") or text.startswith("没有"))
