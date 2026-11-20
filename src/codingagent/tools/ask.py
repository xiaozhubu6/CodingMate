"""AskUserQuestion: structured questions rendered by the UI."""

from __future__ import annotations

import json
from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


class AskUserQuestionTool(BaseTool):
    name = "AskUserQuestion"
    read_only = True
    description = "向用户提出选择题并等待回答。适合需要用户在几个方案中选择时使用。"
    input_schema = schema(
        {
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string"},
                        "header": {"type": "string", "description": "短标签"},
                        "options": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {"type": "string"},
                                    "description": {"type": "string"},
                                },
                                "required": ["label"],
                                "additionalProperties": False,
                            },
                        },
                        "multiSelect": {"type": "boolean"},
                    },
                    "required": ["question", "options"],
                    "additionalProperties": False,
                },
            }
        },
        ["questions"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        questions = args.get("questions")
        if not isinstance(questions, list) or not questions:
            return ToolResult("questions 不能为空", is_error=True)
        if ctx.ask_user is None:
            return ToolResult("当前界面不支持结构化提问，请直接用文字询问用户。", is_error=True)
        try:
            answers = ctx.ask_user({"questions": questions})
        except Exception as exc:  # noqa: BLE001 - the UI is an external boundary
            return ToolResult(f"提问失败：{exc}", is_error=True)
        return ToolResult(json.dumps(answers, ensure_ascii=False, indent=2))
