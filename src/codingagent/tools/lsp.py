"""LSP tool: diagnostics, definition, references, hover, workspace symbols."""

from __future__ import annotations

from typing import Any

from codingagent.engine.lsp_client import (
    LspError,
    LspManager,
    _uri_to_path,
    load_lsp_config,
)
from codingagent.security.path_scope import PathEscape, display_path, resolve_in_workspace
from codingagent.tools.base import BaseTool, ToolContext, ToolResult, schema

SEVERITY = {1: "error", 2: "warning", 3: "info", 4: "hint"}


def _manager(ctx: ToolContext) -> LspManager:
    manager = ctx.state.get("lsp")
    if manager is None:
        configs, _problems = load_lsp_config(ctx.workspace)
        manager = LspManager(configs, ctx.workspace)
        ctx.state["lsp"] = manager
    return manager


def _location_text(location: dict[str, Any], workspace) -> str:
    uri = location.get("uri") or location.get("targetUri") or ""
    position = (
        (location.get("range") or {}).get("start")
        or (location.get("targetSelectionRange") or {}).get("start")
        or {}
    )
    if not uri:
        return "(无效位置)"
    path = _uri_to_path(uri)
    line = int(position.get("line", 0)) + 1
    character = int(position.get("character", 0)) + 1
    return f"{display_path(workspace, path)}:{line}:{character}"


def _hover_text(contents: Any) -> str:
    if isinstance(contents, str):
        return contents
    if isinstance(contents, list):
        return "\n".join(_hover_text(item) for item in contents)
    if isinstance(contents, dict):
        return str(contents.get("value") or contents.get("language") or "")
    return ""


class LspTool(BaseTool):
    name = "Lsp"
    read_only = True
    description = (
        "查询语言服务器：诊断、跳转定义、查找引用、悬停信息、工作区符号、"
        "补全候选、文档格式化方案、代码动作。"
        "需要工作区 .codingagent/lsp.json 或 ~/.codingagent/lsp.json。"
    )
    input_schema = schema(
        {
            "action": {
                "type": "string",
                "enum": [
                    "diagnostics",
                    "definition",
                    "references",
                    "hover",
                    "symbols",
                    "completion",
                    "formatting",
                    "code_action",
                ],
            },
            "path": {"type": "string", "description": "相对工作区的文件路径"},
            "line": {"type": "integer", "description": "行号，从 1 开始"},
            "character": {"type": "integer", "description": "列号，从 1 开始"},
            "query": {"type": "string", "description": "工作区符号搜索词"},
        },
        ["action"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        action = str(args.get("action", ""))
        manager = _manager(ctx)
        try:
            if action == "symbols":
                client = manager.any_client()
                result = client.request(
                    "workspace/symbol", {"query": str(args.get("query") or "")}
                )
                return ToolResult(self._format_symbols(result or [], ctx))

            if not args.get("path"):
                return ToolResult(f"{action} 需要 path", is_error=True)
            try:
                path = resolve_in_workspace(ctx.workspace, str(args["path"]))
            except PathEscape as exc:
                return ToolResult(str(exc), is_error=True)
            if not path.exists():
                return ToolResult(f"文件不存在：{args['path']}", is_error=True)

            client = manager.client_for(path)
            line = max(0, int(args.get("line") or 1) - 1)
            character = max(0, int(args.get("character") or 1) - 1)

            if action == "diagnostics":
                diagnostics = client.diagnostics(path)
                return ToolResult(self._format_diagnostics(diagnostics, path, ctx))

            position = client.position(path, line, character)
            if action == "definition":
                result = client.request("textDocument/definition", position)
                locations = result if isinstance(result, list) else [result] if result else []
                text = "\n".join(_location_text(item, ctx.workspace) for item in locations)
                return ToolResult(text or "没有定义位置")
            if action == "references":
                params = dict(position)
                params["context"] = {"includeDeclaration": True}
                result = client.request("textDocument/references", params)
                locations = result if isinstance(result, list) else []
                text = "\n".join(_location_text(item, ctx.workspace) for item in locations)
                return ToolResult(text or "没有引用")
            if action == "hover":
                result = client.request("textDocument/hover", position)
                text = _hover_text((result or {}).get("contents"))
                return ToolResult(text or "没有悬停信息")
            if action == "completion":
                items = client.completion(path, line, character)
                return ToolResult(self._format_completions(items))
            if action == "formatting":
                edits = client.formatting(path)
                return ToolResult(self._format_edits(edits))
            if action == "code_action":
                actions = client.code_actions(path, line, character)
                return ToolResult(self._format_code_actions(actions))
            return ToolResult(f"未知 action：{action}", is_error=True)
        except LspError as exc:
            return ToolResult(str(exc), is_error=True)

    @staticmethod
    def _format_completions(items: list[dict[str, Any]]) -> str:
        if not items:
            return "没有补全候选"
        lines = []
        for item in items:
            label = str(item.get("label") or "")
            detail = str(item.get("detail") or "")
            kind = item.get("kind")
            lines.append(f"{label} (kind={kind}) {detail}".rstrip())
        return "\n".join(lines)

    @staticmethod
    def _format_edits(edits: list[dict[str, Any]]) -> str:
        if not edits:
            return "没有需要格式化的改动"
        lines = []
        for edit in edits:
            rng = edit.get("range") or {}
            start = rng.get("start") or {}
            new_text = str(edit.get("newText") or "")
            preview = new_text[:80].replace("\n", "\\n")
            lines.append(
                f"{int(start.get('line', 0)) + 1}:{int(start.get('character', 0)) + 1} → {preview}"
            )
        return "建议的文本编辑（本工具不直接落盘，可用 Edit 应用）：\n" + "\n".join(lines)

    @staticmethod
    def _format_code_actions(actions: list[dict[str, Any]]) -> str:
        if not actions:
            return "没有可用的代码动作"
        lines = []
        for action in actions:
            title = str(action.get("title") or "(无标题)")
            kind = str(action.get("kind") or "")
            lines.append(f"- {title} [{kind}]".rstrip())
        return "\n".join(lines)

    def _format_diagnostics(self, diagnostics, path, ctx: ToolContext) -> str:
        if not diagnostics:
            return "没有诊断信息"
        lines = []
        for item in diagnostics:
            start = (item.get("range") or {}).get("start") or {}
            line = int(start.get("line", 0)) + 1
            character = int(start.get("character", 0)) + 1
            severity = SEVERITY.get(item.get("severity"), "info")
            message = str(item.get("message") or "").strip()
            code = item.get("code")
            suffix = f" [{code}]" if code else ""
            lines.append(
                f"{display_path(ctx.workspace, path)}:{line}:{character} "
                f"{severity}: {message}{suffix}"
            )
        return "\n".join(lines)

    @staticmethod
    def _format_symbols(symbols, ctx: ToolContext) -> str:
        if not symbols:
            return "没有匹配的符号"
        lines = []
        for symbol in symbols:
            location = symbol.get("location") or {}
            where = _location_text(location, ctx.workspace)
            lines.append(f"{symbol.get('name')} (kind={symbol.get('kind')}) {where}")
        return "\n".join(lines)
