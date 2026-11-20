"""Plugin-provided tools: shell commands that receive JSON on stdin.

The command comes from a local plugin manifest the user installed, so it is
trusted the same way a git hook is. It still goes through the normal permission
gate unless the manifest marks it read-only.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from codingagent.security.sandbox import SandboxUnavailable, run_shell
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, truncate


class PluginToolAdapter(BaseTool):
    def __init__(self, plugin_name: str, spec: dict[str, Any]):
        self.plugin_name = plugin_name
        self.name = f"plugin__{plugin_name}__{spec['name']}"
        self.description = str(spec.get("description") or f"{plugin_name} 插件工具")
        schema = spec.get("input_schema")
        self.input_schema = (
            schema
            if isinstance(schema, dict) and schema.get("type") == "object"
            else {"type": "object", "properties": {}}
        )
        self.read_only = bool(spec.get("read_only"))
        self.command = str(spec["command"])

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            proc = run_shell(
                self.command,
                ctx.workspace,
                60,
                sandbox=bool(ctx.state.get("sandbox")),
                input_text=json.dumps(args, ensure_ascii=False),
            )
        except SandboxUnavailable as exc:
            return ToolResult(str(exc), is_error=True)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return ToolResult(f"插件工具执行失败：{exc}", is_error=True)
        parts = []
        if proc.stdout.strip():
            parts.append(proc.stdout.rstrip())
        if proc.stderr.strip():
            parts.append(f"[stderr]\n{proc.stderr.rstrip()}")
        parts.append(f"[exit {proc.returncode}]")
        return ToolResult(
            truncate("\n".join(parts)), is_error=proc.returncode != 0
        )
