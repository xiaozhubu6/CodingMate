"""Skill: load a discovered skill's instructions."""

from __future__ import annotations

from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema


class SkillTool(BaseTool):
    name = "Skill"
    read_only = True
    description = "加载一个技能，返回它的完整操作说明，然后按说明执行。"
    input_schema = schema(
        {
            "name": {"type": "string", "description": "技能名"},
            "args": {"type": "string", "description": "可选参数，原样传给说明末尾"},
        },
        ["name"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        skills = ctx.state.get("skills") or {}
        name = str(args.get("name", "")).strip()
        skill = skills.get(name)
        if skill is None:
            available = ", ".join(sorted(skills)) or "（无）"
            return ToolResult(f"未知技能：{name}。可用技能：{available}", is_error=True)
        parts = [f"# 技能：{skill.name}", skill.body.strip()]
        if args.get("args"):
            parts.append(f"\n本次参数：{args['args']}")
        parts.append(f"\n技能目录：{skill.path}")
        return ToolResult("\n\n".join(parts))
