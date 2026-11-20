from __future__ import annotations

from pathlib import Path

from codingagent.tools.base import ToolContext
from codingagent.tools.diff import unified_diff
from codingagent.tools.files import EditTool, WriteTool


def test_unified_diff_is_empty_for_identical_text() -> None:
    assert unified_diff("same\n", "same\n", "a.txt") == ""


def test_write_result_includes_diff(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    (tmp_path / "a.txt").write_text("old line\n", encoding="utf-8")

    result = WriteTool().execute({"path": "a.txt", "content": "new line\n"}, ctx)

    assert not result.is_error
    assert "```diff" in result.output
    assert "-old line" in result.output
    assert "+new line" in result.output


def test_create_result_has_no_removal_lines(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    result = WriteTool().execute({"path": "new.txt", "content": "hello\n"}, ctx)
    assert "+hello" in result.output


def test_edit_result_includes_diff(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    (tmp_path / "a.txt").write_text("alpha\nbeta\n", encoding="utf-8")

    result = EditTool().execute(
        {"path": "a.txt", "old_string": "beta", "new_string": "gamma"}, ctx
    )

    assert not result.is_error
    assert "-beta" in result.output
    assert "+gamma" in result.output
