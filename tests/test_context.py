from __future__ import annotations

from pathlib import Path

from codingagent.app.context import (
    REFERENCE_MARKER,
    expand_references,
    strip_reference_context,
)


def test_expand_attaches_file_contents(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("print('hello')\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "b.py").write_text("x = 1\n", encoding="utf-8")

    expansion = expand_references(tmp_path, "看看 @a.py 和 @src/b.py")

    assert expansion.files == ["a.py", "src/b.py"]
    assert "print('hello')" in expansion.text
    assert "x = 1" in expansion.text
    assert REFERENCE_MARKER in expansion.text


def test_strip_returns_the_typed_text(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("body\n", encoding="utf-8")
    expansion = expand_references(tmp_path, "question @a.py")
    assert strip_reference_context(expansion.text) == "question @a.py"


def test_missing_file_is_reported(tmp_path: Path) -> None:
    expansion = expand_references(tmp_path, "@nope.py")
    assert expansion.files == []
    assert expansion.text == "@nope.py"
    assert any("不存在" in problem for problem in expansion.problems)


def test_path_escape_is_rejected(tmp_path: Path) -> None:
    expansion = expand_references(tmp_path, "@../secret.txt")
    assert expansion.files == []
    assert any("越出工作区" in problem for problem in expansion.problems)


def test_binary_file_is_skipped(tmp_path: Path) -> None:
    (tmp_path / "bin.dat").write_bytes(b"\x00\x01\x02")
    expansion = expand_references(tmp_path, "@bin.dat")
    assert any("二进制" in problem for problem in expansion.problems)


def test_large_file_is_truncated(tmp_path: Path) -> None:
    (tmp_path / "big.txt").write_text("x" * 25_000, encoding="utf-8")
    expansion = expand_references(tmp_path, "@big.txt")
    assert "已截断" in expansion.text


def test_plain_url_is_ignored(tmp_path: Path) -> None:
    expansion = expand_references(tmp_path, "see @https://example.com")
    assert expansion.files == []
