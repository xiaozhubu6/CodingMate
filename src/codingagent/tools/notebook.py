"""NotebookEdit: edit Jupyter .ipynb cells."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from codingagent.security.path_scope import PathEscape, display_path, resolve_in_workspace
from codingagent.tools.base import (
    BaseTool,
    ToolContext,
    ToolResult,
    atomic_write,
    schema,
)


def _new_cell(cell_type: str, source: str) -> dict[str, Any]:
    cell: dict[str, Any] = {
        "cell_type": cell_type,
        "id": uuid.uuid4().hex[:8],
        "metadata": {},
        "source": source.splitlines(keepends=True),
    }
    if cell_type == "code":
        cell["outputs"] = []
        cell["execution_count"] = None
    return cell


def _cell_index(cells: list[dict], cell_id: str | None, index: int | None) -> int | None:
    if cell_id:
        for i, cell in enumerate(cells):
            if cell.get("id") == cell_id:
                return i
        return None
    if index is not None:
        if 0 <= index < len(cells):
            return index
        return None
    return None


class NotebookEditTool(BaseTool):
    name = "NotebookEdit"
    read_only = False
    description = "编辑 .ipynb 的单元格：替换、插入或删除。"
    input_schema = schema(
        {
            "path": {"type": "string", "description": "相对工作区的 .ipynb 路径"},
            "cell_id": {"type": "string", "description": "单元格 id"},
            "index": {"type": "integer", "description": "单元格下标（插入时为插入位置）"},
            "new_source": {"type": "string", "description": "新的单元格内容"},
            "cell_type": {
                "type": "string",
                "enum": ["code", "markdown"],
                "description": "默认沿用原类型",
            },
            "edit_mode": {
                "type": "string",
                "enum": ["replace", "insert", "delete"],
                "description": "默认 replace",
            },
        },
        ["path"],
    )

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        try:
            path = resolve_in_workspace(ctx.workspace, str(args["path"]))
        except PathEscape as exc:
            return ToolResult(str(exc), is_error=True)
        if not path.exists():
            return ToolResult(f"notebook 不存在：{args['path']}", is_error=True)

        try:
            notebook = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return ToolResult(f"无法解析 notebook：{exc}", is_error=True)
        cells = notebook.get("cells")
        if not isinstance(cells, list):
            return ToolResult("不是有效的 notebook（缺少 cells）", is_error=True)

        mode = str(args.get("edit_mode") or "replace")
        cell_id = args.get("cell_id")
        index = args.get("index")
        if index is not None:
            index = int(index)
        new_source = str(args.get("new_source") or "")

        if mode == "insert":
            position = index if index is not None else len(cells)
            position = max(0, min(position, len(cells)))
            cell_type = str(args.get("cell_type") or "code")
            cells.insert(position, _new_cell(cell_type, new_source))
            message = f"已在第 {position} 位插入 {cell_type} 单元格"
        else:
            target = _cell_index(cells, cell_id, index)
            if target is None:
                return ToolResult("找不到指定的单元格（检查 cell_id 或 index）", is_error=True)
            if mode == "delete":
                removed = cells.pop(target)
                message = f"已删除第 {target} 个单元格（{removed.get('cell_type')}）"
            else:
                cell = cells[target]
                cell_type = str(args.get("cell_type") or cell.get("cell_type") or "code")
                if cell_type != cell.get("cell_type"):
                    replacement = _new_cell(cell_type, new_source)
                    replacement["id"] = cell.get("id", replacement["id"])
                    cells[target] = replacement
                else:
                    cell["source"] = new_source.splitlines(keepends=True)
                message = f"已更新第 {target} 个单元格"

        atomic_write(
            path, json.dumps(notebook, ensure_ascii=False, indent=1) + "\n"
        )
        return ToolResult(f"{message}：{display_path(ctx.workspace, path)}")
