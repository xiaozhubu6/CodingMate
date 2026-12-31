from __future__ import annotations

from pathlib import Path

import pytest

from codingagent.security.path_scope import PathEscape, resolve_in_workspace
from codingagent.tools.base import ToolContext
from codingagent.tools.files import EditTool, GlobTool, GrepTool, ReadTool, WriteTool


@pytest.fixture()
def ctx(tmp_path: Path) -> ToolContext:
    return ToolContext(workspace=tmp_path)


def test_read_numbers_lines(ctx: ToolContext) -> None:
    (ctx.workspace / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    result = ReadTool().execute({"path": "a.txt"}, ctx)
    assert not result.is_error
    assert "     1\tone" in result.output
    assert "     2\ttwo" in result.output


def test_path_escape_is_denied(ctx: ToolContext) -> None:
    with pytest.raises(PathEscape):
        resolve_in_workspace(ctx.workspace, "../outside.txt")
    result = ReadTool().execute({"path": "../outside.txt"}, ctx)
    assert result.is_error


def test_write_then_edit(ctx: ToolContext) -> None:
    write = WriteTool()
    assert not write.execute({"path": "sub/hello.py", "content": "x = 1\n"}, ctx).is_error
    assert (ctx.workspace / "sub" / "hello.py").read_text() == "x = 1\n"

    edit = EditTool()
    result = edit.execute(
        {"path": "sub/hello.py", "old_string": "x = 1", "new_string": "x = 2"}, ctx
    )
    assert not result.is_error
    assert (ctx.workspace / "sub" / "hello.py").read_text() == "x = 2\n"


def test_edit_requires_unique_match(ctx: ToolContext) -> None:
    (ctx.workspace / "dup.txt").write_text("a\na\n", encoding="utf-8")
    result = EditTool().execute(
        {"path": "dup.txt", "old_string": "a", "new_string": "b"}, ctx
    )
    assert result.is_error
    assert "2" in result.output


def test_glob_and_grep(ctx: ToolContext) -> None:
    (ctx.workspace / "src").mkdir()
    (ctx.workspace / "src" / "one.py").write_text("needle = 1\n", encoding="utf-8")
    (ctx.workspace / "src" / "two.txt").write_text("nothing\n", encoding="utf-8")

    globbed = GlobTool().execute({"pattern": "**/*.py"}, ctx)
    assert "src/one.py" in globbed.output

    grepped = GrepTool().execute({"pattern": "needle"}, ctx)
    assert "src/one.py:1" in grepped.output


def test_glob_star_py_is_not_recursive(ctx: ToolContext) -> None:
    (ctx.workspace / "root.py").write_text("x=1\n", encoding="utf-8")
    (ctx.workspace / "src").mkdir()
    (ctx.workspace / "src" / "one.py").write_text("x=2\n", encoding="utf-8")
    globbed = GlobTool().execute({"pattern": "*.py"}, ctx)
    assert "root.py" in globbed.output
    assert "src/one.py" not in globbed.output


def test_glob_and_grep_skip_dependency_dirs(ctx: ToolContext) -> None:
    (ctx.workspace / "src").mkdir()
    (ctx.workspace / "src" / "one.py").write_text("needle = 1\n", encoding="utf-8")
    junk = ctx.workspace / "node_modules" / "pkg"
    junk.mkdir(parents=True)
    (junk / "hidden.py").write_text("needle = 2\n", encoding="utf-8")

    globbed = GlobTool().execute({"pattern": "**/*.py"}, ctx)
    assert "src/one.py" in globbed.output
    assert "hidden.py" not in globbed.output
    assert "node_modules" not in globbed.output

    grepped = GrepTool().execute({"pattern": "needle"}, ctx)
    assert "src/one.py:1" in grepped.output
    assert "hidden.py" not in grepped.output
