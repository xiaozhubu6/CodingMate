"""MCP resources, prompts and auth, exposed as tools."""

from __future__ import annotations

import json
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


class McpAuthTool(BaseTool):
    name = "McpAuth"
    read_only = False
    description = (
        "给 HTTP 类型的 MCP 服务器附加授权令牌并做 ping 验证；"
        "也可以只检查某台服务器的健康状态（不给 token 时）。"
    )
    input_schema = schema(
        {
            "server": {"type": "string"},
            "token": {"type": "string", "description": "授权令牌；为空则只做健康检查"},
            "header": {"type": "string", "description": "请求头名，默认 Authorization"},
            "scheme": {"type": "string", "description": "前缀，默认 Bearer"},
        },
        ["server"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        manager = _manager(ctx)
        if manager is None:
            return ToolResult("没有已连接的 MCP 服务器", is_error=True)
        name = str(args["server"])
        token = str(args.get("token") or "")
        if not token:
            report = manager.healthcheck()
            if name not in report:
                return ToolResult(f"服务器未连接：{name}", is_error=True)
            return ToolResult(json.dumps(report[name], ensure_ascii=False))
        report = manager.authorize(
            name,
            token,
            header=str(args.get("header") or "Authorization"),
            scheme=str(args.get("scheme") or "Bearer"),
        )
        is_error = report.get("status") not in ("healthy",)
        return ToolResult(json.dumps(report, ensure_ascii=False), is_error=is_error)
