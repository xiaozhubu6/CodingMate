from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Iterator

import pytest

from codingagent.tools.base import ToolContext
from codingagent.tools.lsp import LspTool

FIXTURE = Path(__file__).parent / "fixtures" / "fake_lsp_server.py"


@pytest.fixture()
def ctx(tmp_path: Path) -> Iterator[ToolContext]:
    (tmp_path / ".codingagent").mkdir()
    (tmp_path / ".codingagent" / "lsp.json").write_text(
        json.dumps(
            {
                "servers": {
                    "fake": {
                        "command": sys.executable,
                        "args": [str(FIXTURE)],
                        "extensions": [".py"],
                        "timeout": 20,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "a.py").write_text("x = 1\ny = x\n", encoding="utf-8")
    context = ToolContext(workspace=tmp_path)
    yield context
    manager = context.state.get("lsp")
    if manager is not None:
        manager.close()


def test_diagnostics(ctx: ToolContext) -> None:
    result = LspTool().execute({"action": "diagnostics", "path": "a.py"}, ctx)
    assert not result.is_error, result.output
    assert "a.py:1:3 error: fake diagnostic [F001]" in result.output


def test_didchange_refreshes_diagnostics(ctx: ToolContext) -> None:
    tool = LspTool()
    first = tool.execute({"action": "diagnostics", "path": "a.py"}, ctx)
    assert "fake diagnostic" in first.output

    (ctx.workspace / "a.py").write_text("x = 2\ny = x\n", encoding="utf-8")

    second = tool.execute({"action": "diagnostics", "path": "a.py"}, ctx)
    assert "changed diagnostic" in second.output


def test_definition_and_references(ctx: ToolContext) -> None:
    tool = LspTool()

    definition = tool.execute(
        {"action": "definition", "path": "a.py", "line": 1, "character": 1}, ctx
    )
    assert "a.py:5:1" in definition.output

    references = tool.execute(
        {"action": "references", "path": "a.py", "line": 1, "character": 1}, ctx
    )
    assert "a.py:2:1" in references.output
    assert "a.py:4:3" in references.output


def test_hover(ctx: ToolContext) -> None:
    result = LspTool().execute(
        {"action": "hover", "path": "a.py", "line": 1, "character": 1}, ctx
    )
    assert "hover text" in result.output


def test_workspace_symbols(ctx: ToolContext) -> None:
    result = LspTool().execute({"action": "symbols", "query": "demo"}, ctx)
    assert "demo" in result.output


def test_completion(ctx: ToolContext) -> None:
    result = LspTool().execute(
        {"action": "completion", "path": "a.py", "line": 1, "character": 1}, ctx
    )
    assert not result.is_error
    assert "append" in result.output
    assert "abs" in result.output


def test_formatting_returns_edits_without_writing(ctx: ToolContext) -> None:
    result = LspTool().execute({"action": "formatting", "path": "a.py"}, ctx)
    assert not result.is_error
    assert "x = 1" in result.output
    # The tool only reports edits; the file stays untouched.
    assert (ctx.workspace / "a.py").read_text(encoding="utf-8") == "x = 1\ny = x\n"


def test_code_actions(ctx: ToolContext) -> None:
    result = LspTool().execute(
        {"action": "code_action", "path": "a.py", "line": 1, "character": 1}, ctx
    )
    assert not result.is_error
    assert "Organize imports" in result.output
    assert "Fix F001" in result.output


def test_missing_path_is_reported(ctx: ToolContext) -> None:
    result = LspTool().execute({"action": "diagnostics"}, ctx)
    assert result.is_error


def test_unsupported_extension_is_reported(ctx: ToolContext) -> None:
    (ctx.workspace / "a.txt").write_text("x", encoding="utf-8")
    result = LspTool().execute({"action": "diagnostics", "path": "a.txt"}, ctx)
    assert result.is_error
    assert "没有为" in result.output
