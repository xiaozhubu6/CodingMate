"""TodoWrite: keep a task list for the current session."""

from __future__ import annotations

from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema

STATUS_MARK = {"pending": "[ ]", "in_progress": "[~]", "completed": "[x]"}


class TodoWriteTool(BaseTool):
    name = "TodoWrite"
    read_only = True
    description = (
        "创建或更新本次会话的任务清单。每次调用传入完整清单，用来替换旧清单。"
    )
    input_schema = schema(
        {
            "todos": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "content": {"type": "string", "description": "任务描述"},
                        "status": {
                            "type": "string",
                            "enum": ["pending", "in_progress", "completed"],
                        },
                        "activeForm": {
                            "type": "string",
                            "description": "进行中时展示的短语",
                        },
                    },
                    "required": ["content", "status"],
                    "additionalProperties": False,
                },
            }
        },
        ["todos"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        todos = args.get("todos")
        if not isinstance(todos, list):
            return ToolResult("todos 必须是数组", is_error=True)
        cleaned: list[dict[str, str]] = []
        for index, raw in enumerate(todos):
            if not isinstance(raw, dict) or not raw.get("content"):
                return ToolResult(f"第 {index + 1} 项缺少 content", is_error=True)
            status = raw.get("status", "pending")
            if status not in STATUS_MARK:
                return ToolResult(f"第 {index + 1} 项 status 无效：{status}", is_error=True)
            cleaned.append(
                {
                    "content": str(raw["content"]),
                    "status": status,
                    "activeForm": str(raw.get("activeForm", "")),
                }
            )
        ctx.state["todos"] = cleaned
        if not cleaned:
            return ToolResult("清单已清空")
        lines = [
            f"{STATUS_MARK[item['status']]} {i + 1}. {item['content']}"
            + (f" — {item['activeForm']}" if item["activeForm"] else "")
            for i, item in enumerate(cleaned)
        ]
        return ToolResult("\n".join(lines))
