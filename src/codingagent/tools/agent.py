"""Agent: run one or more read-only sub-tasks in isolated contexts."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema

MAX_PARALLEL = 4


class AgentTool(BaseTool):
    name = "Agent"
    read_only = True
    description = (
        "派生子代理执行独立的只读任务（探索、检索、总结）。"
        "传 tasks 可以并行跑多个子任务，各自有独立上下文，只返回结论。"
    )
    input_schema = schema(
        {
            "prompt": {"type": "string", "description": "单个任务的完整描述"},
            "tasks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "prompt": {"type": "string"},
                        "name": {"type": "string"},
                    },
                    "required": ["prompt"],
                    "additionalProperties": False,
                },
            },
        }
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if ctx.run_subagent is None:
            return ToolResult("当前运行环境不支持子代理", is_error=True)

        tasks: list[tuple[str, str]] = []
        if isinstance(args.get("tasks"), list):
            for index, task in enumerate(args["tasks"]):
                prompt = str((task or {}).get("prompt", "")).strip()
                if prompt:
                    tasks.append((str((task or {}).get("name") or f"任务 {index + 1}"), prompt))
        prompt = str(args.get("prompt", "")).strip()
        if prompt:
            tasks.append(("任务", prompt))
        if not tasks:
            return ToolResult("prompt 或 tasks 不能为空", is_error=True)

        if len(tasks) == 1:
            name, single = tasks[0]
            try:
                return ToolResult(_format(name, ctx.run_subagent(single)))
            except Exception as exc:  # noqa: BLE001 - sub-agent failure is a tool result
                return ToolResult(f"子代理执行失败：{exc}", is_error=True)

        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(tasks))) as pool:
            futures = [
                (name, pool.submit(ctx.run_subagent, task_prompt))
                for name, task_prompt in tasks
            ]
            parts: list[str] = []
            errors = 0
            for name, future in futures:
                try:
                    parts.append(_format(name, future.result()))
                except Exception as exc:  # noqa: BLE001
                    errors += 1
                    parts.append(f"## {name}\n执行失败：{exc}")
        return ToolResult("\n\n".join(parts), is_error=errors == len(parts))


def _format(name: str, output: str) -> str:
    return f"## {name}\n{output}"
