"""Plan mode: explore read-only, then get the plan approved before acting."""

from __future__ import annotations

from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema

ENTER_PROMPT = """已进入计划模式：现在只允许只读工具（Read/Glob/Grep/WebFetch/WebSearch 等）。
先用这些工具把情况弄清楚，然后调用 ExitPlanMode 提交一份具体计划：
要做哪些改动、涉及哪些文件、如何验证。计划获得用户批准后才会退出计划模式。"""


class EnterPlanModeTool(BaseTool):
    name = "EnterPlanMode"
    read_only = True
    description = "进入计划模式：只读探索，先出方案再动手。"
    input_schema = schema({})

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        ctx.state["plan_mode"] = True
        return ToolResult(ENTER_PROMPT)


class ExitPlanModeTool(BaseTool):
    name = "ExitPlanMode"
    read_only = True
    description = "提交计划并请求用户批准；批准后退出计划模式。"
    input_schema = schema(
        {"plan": {"type": "string", "description": "具体计划：改动、文件、验证方式"}},
        ["plan"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        plan = str(args.get("plan", "")).strip()
        if not plan:
            return ToolResult("plan 不能为空", is_error=True)
        if ctx.ask_user is None:
            return ToolResult("当前界面不支持计划审批", is_error=True)
        answer = ctx.ask_user(
            {
                "questions": [
                    {
                        "question": f"是否按这个计划执行？\n\n{plan}",
                        "header": "计划审批",
                        "options": [
                            {"label": "批准执行", "description": "退出计划模式并开始实施"},
                            {"label": "继续规划", "description": "保持只读，继续完善方案"},
                        ],
                    }
                ]
            }
        )
        decision = next(iter(answer.values()), "") if answer else ""
        if "批准" in str(decision):
            ctx.state["plan_mode"] = False
            return ToolResult("计划已批准，可以开始执行。")
        return ToolResult("用户暂时不批准，继续在计划模式下完善方案。")
