from __future__ import annotations

import json
from pathlib import Path

from codingagent.tools.ask import AskUserQuestionTool
from codingagent.tools.base import ToolContext
from codingagent.tools.notebook import NotebookEditTool
from codingagent.tools.registry import default_registry
from codingagent.tools.search import ToolSearchTool
from codingagent.tools.todo import TodoWriteTool
from codingagent.tools.web import parse_ddg_results


def ctx(tmp_path: Path) -> ToolContext:
    return ToolContext(workspace=tmp_path)


def test_todo_write_stores_and_formats(tmp_path: Path) -> None:
    context = ctx(tmp_path)
    result = TodoWriteTool().execute(
        {
            "todos": [
                {"content": "读代码", "status": "completed"},
                {"content": "改 bug", "status": "in_progress", "activeForm": "正在改"},
                {"content": "跑测试", "status": "pending"},
            ]
        },
        context,
    )
    assert not result.is_error
    assert "[x] 1. 读代码" in result.output
    assert "[~] 2. 改 bug — 正在改" in result.output
    assert len(context.state["todos"]) == 3


def test_todo_write_rejects_bad_status(tmp_path: Path) -> None:
    result = TodoWriteTool().execute(
        {"todos": [{"content": "x", "status": "done"}]}, ctx(tmp_path)
    )
    assert result.is_error


def test_tool_search_finds_grep(tmp_path: Path) -> None:
    context = ctx(tmp_path)
    context.tools = default_registry()
    result = ToolSearchTool().execute({"query": "grep"}, context)
    assert not result.is_error
    assert "Grep" in result.output


def test_ask_without_ui_returns_error(tmp_path: Path) -> None:
    result = AskUserQuestionTool().execute(
        {"questions": [{"question": "Q?", "options": [{"label": "A"}]}]},
        ctx(tmp_path),
    )
    assert result.is_error


def test_ask_returns_answers_from_handler(tmp_path: Path) -> None:
    context = ctx(tmp_path)
    context.ask_user = lambda payload: {"Q?": "A"}
    result = AskUserQuestionTool().execute(
        {"questions": [{"question": "Q?", "options": [{"label": "A"}]}]},
        context,
    )
    assert not result.is_error
    assert json.loads(result.output) == {"Q?": "A"}


def write_notebook(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "cells": [
                    {
                        "cell_type": "code",
                        "id": "a1",
                        "metadata": {},
                        "source": ["print(1)\n"],
                        "outputs": [],
                        "execution_count": None,
                    },
                    {
                        "cell_type": "markdown",
                        "id": "b2",
                        "metadata": {},
                        "source": ["# title\n"],
                    },
                ],
                "metadata": {},
                "nbformat": 4,
                "nbformat_minor": 5,
            }
        ),
        encoding="utf-8",
    )


def notebook(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_notebook_replace_by_id(tmp_path: Path) -> None:
    path = tmp_path / "nb.ipynb"
    write_notebook(path)
    result = NotebookEditTool().execute(
        {"path": "nb.ipynb", "cell_id": "a1", "new_source": "print(2)"}, ctx(tmp_path)
    )
    assert not result.is_error
    data = notebook(path)
    assert data["cells"][0]["source"] == ["print(2)"]
    assert data["cells"][0]["cell_type"] == "code"


def test_notebook_insert_and_delete(tmp_path: Path) -> None:
    path = tmp_path / "nb.ipynb"
    write_notebook(path)
    tool = NotebookEditTool()
    assert not tool.execute(
        {"path": "nb.ipynb", "edit_mode": "insert", "index": 1, "new_source": "x = 1"},
        ctx(tmp_path),
    ).is_error
    assert len(notebook(path)["cells"]) == 3

    assert not tool.execute(
        {"path": "nb.ipynb", "edit_mode": "delete", "index": 1}, ctx(tmp_path)
    ).is_error
    assert len(notebook(path)["cells"]) == 3 - 1


def test_notebook_type_switch_drops_outputs(tmp_path: Path) -> None:
    path = tmp_path / "nb.ipynb"
    write_notebook(path)
    result = NotebookEditTool().execute(
        {
            "path": "nb.ipynb",
            "cell_id": "a1",
            "cell_type": "markdown",
            "new_source": "hello",
        },
        ctx(tmp_path),
    )
    assert not result.is_error
    cell = notebook(path)["cells"][0]
    assert cell["cell_type"] == "markdown"
    assert "outputs" not in cell


def test_notebook_rejects_path_escape(tmp_path: Path) -> None:
    result = NotebookEditTool().execute(
        {"path": "../x.ipynb", "index": 0, "new_source": "x"}, ctx(tmp_path)
    )
    assert result.is_error


def test_ddg_parser_extracts_results() -> None:
    html = """
    <a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com&amp;rut=abc">Example Site</a>
    <a class="result__snippet">A useful <b>site</b>.</a>
    """
    results = parse_ddg_results(html)
    assert results[0]["title"] == "Example Site"
    assert results[0]["url"] == "https://example.com"
    assert results[0]["snippet"] == "A useful site."
