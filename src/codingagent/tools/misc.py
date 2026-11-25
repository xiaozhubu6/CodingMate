"""Small tools: Sleep, SendUserMessage, Config, StructuredOutput, REPL."""

from __future__ import annotations

import contextlib
import io
import json
import time
import traceback
from typing import Any

from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema

# Runtime-only keys the Config tool is allowed to touch.
CONFIG_KEYS = ("model", "effort", "thinking", "max_tokens", "sandbox", "telemetry")


class SleepTool(BaseTool):
    name = "Sleep"
    read_only = True
    description = "等待指定秒数（最多 60 秒），可被用户中断。用于轮询场景。"
    input_schema = schema({"seconds": {"type": "integer"}}, ["seconds"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        seconds = max(0, min(int(args["seconds"]), 60))
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if ctx.stopped():
                return ToolResult("等待被用户中断", is_error=True)
            time.sleep(min(0.2, deadline - time.monotonic()))
        return ToolResult(f"已等待 {seconds} 秒")


class SendUserMessageTool(BaseTool):
    name = "SendUserMessage"
    read_only = True
    description = "在工具执行过程中主动向用户发送一条说明或阶段性结论。"
    input_schema = schema({"message": {"type": "string"}}, ["message"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        message = str(args["message"])
        if ctx.notify is not None:
            ctx.notify(message)
        return ToolResult(f"已向用户发送：{message}")


class ConfigTool(BaseTool):
    name = "Config"
    read_only = False
    description = (
        "读取或修改本次运行的配置（不写磁盘）。无参数时返回当前配置；"
        f"可改键：{', '.join(CONFIG_KEYS)}。"
    )
    input_schema = schema(
        {
            "key": {"type": "string", "enum": list(CONFIG_KEYS)},
            "value": {},
        }
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if not args:
            view = dict(ctx.state.get("config", {}))
            view["sandbox"] = bool(ctx.state.get("sandbox"))
            return ToolResult(json.dumps(view, ensure_ascii=False, indent=2))
        key = str(args["key"])
        if key not in CONFIG_KEYS:
            return ToolResult(f"不允许修改的配置键：{key}", is_error=True)
        value = args.get("value")
        # Bash/后台任务/插件工具从顶层 state 读 sandbox，写进 config 子表不会生效
        if key == "sandbox":
            ctx.state["sandbox"] = bool(value)
        else:
            ctx.state.setdefault("config", {})[key] = value
        return ToolResult(
            json.dumps({"key": key, "value": value}, ensure_ascii=False)
        )


def _validate(value: Any, spec: dict[str, Any], path: str = "$") -> str | None:
    """Minimal JSON Schema subset: type, required, properties, items, enum."""
    expected = spec.get("type")
    types = {
        "object": dict,
        "array": list,
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
        "null": type(None),
    }
    if expected and expected in types and not isinstance(value, types[expected]):
        return f"{path} 应为 {expected}，实际是 {type(value).__name__}"
    if "enum" in spec and value not in spec["enum"]:
        return f"{path} 不在允许值内：{spec['enum']}"
    if expected == "object":
        for required in spec.get("required", []):
            if required not in value:
                return f"{path} 缺少必填字段：{required}"
        for key, subspec in (spec.get("properties") or {}).items():
            if key in value:
                problem = _validate(value[key], subspec, f"{path}.{key}")
                if problem:
                    return problem
    if expected == "array" and isinstance(spec.get("items"), dict):
        for index, item in enumerate(value):
            problem = _validate(item, spec["items"], f"{path}[{index}]")
            if problem:
                return problem
    return None


class StructuredOutputTool(BaseTool):
    name = "StructuredOutput"
    read_only = True
    description = "按给定 JSON Schema 校验并输出结构化数据；校验失败会返回错误说明。"
    input_schema = schema(
        {
            "schema": {"type": "object", "description": "JSON Schema 定义"},
            "data": {"description": "要校验的数据"},
        },
        ["schema", "data"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        spec = args["schema"]
        problem = _validate(args.get("data"), spec)
        if problem:
            return ToolResult(f"结构化输出校验失败：{problem}", is_error=True)
        return ToolResult(json.dumps(args["data"], ensure_ascii=False, indent=2))


class ReplTool(BaseTool):
    name = "REPL"
    read_only = False
    description = (
        "在持久 Python 解释器里执行代码，多次调用共享变量和导入。"
        "返回标准输出；表达式的值会自动打印。"
    )
    input_schema = schema(
        {
            "code": {"type": "string"},
            "reset": {"type": "boolean", "description": "清空解释器状态"},
        },
        ["code"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        # shortcut: 进程内 exec，无沙箱隔离；权限层按写操作处理，只读模式拒绝。
        # 若将来要跑不可信代码，换成子进程解释器并复用 sandbox.prepare。
        repl = ctx.state.get("repl")
        if repl is None or args.get("reset"):
            repl = {"globals": {"__name__": "__repl__"}}
            ctx.state["repl"] = repl
        buffer = io.StringIO()
        try:
            with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
                try:
                    value = eval(args["code"], repl["globals"])  # noqa: S307
                    if value is not None:
                        print(repr(value))
                except SyntaxError:
                    exec(args["code"], repl["globals"])  # noqa: S102
        except Exception:  # noqa: BLE001 - REPL reports failures as tool errors
            return ToolResult(
                buffer.getvalue() + traceback.format_exc(limit=3), is_error=True
            )
        output = buffer.getvalue().rstrip()
        return ToolResult(output or "(无输出)")
