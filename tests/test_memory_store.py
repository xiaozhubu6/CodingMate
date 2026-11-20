from __future__ import annotations

from pathlib import Path

import pytest

from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.engine.memory_store import MemoryError, MemoryStore
from codingagent.tools.base import ToolContext
from codingagent.tools.memory import MemoryReadTool, MemoryWriteTool

CONTENT = """---
name: 偏好
description: 用中文回答，先给结论
type: user
---

用户希望回答简洁。
"""


def test_write_read_and_index(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")

    kind = store.write("user/prefs.md", CONTENT)
    assert kind == "create"
    assert store.read("user/prefs.md") == CONTENT

    index = store.index_markdown()
    assert "偏好" in index
    assert "user/prefs.md" in index
    assert (store.root / "MEMORY.md").is_file()

    assert store.write("user/prefs.md", CONTENT) == "update"


def test_path_escape_is_rejected(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    for bad in ("../x.md", "/etc/passwd", "a/../../b.md"):
        with pytest.raises(MemoryError):
            store.resolve(bad)


@pytest.mark.skipif(not hasattr(Path, "symlink_to"), reason="no symlinks")
def test_symlink_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "memory"
    root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("x", encoding="utf-8")
    (root / "link.md").symlink_to(outside)

    store = MemoryStore(root)
    with pytest.raises(MemoryError):
        store.resolve("link.md")


def test_tools_roundtrip(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    ctx = ToolContext(workspace=tmp_path, state={"memory": store})

    written = MemoryWriteTool().execute(
        {"file_path": "project/notes.md", "content": CONTENT}, ctx
    )
    assert not written.is_error
    assert '"type": "create"' in written.output

    read = MemoryReadTool().execute({"file_path": "project/notes.md"}, ctx)
    assert not read.is_error
    assert "先用结论" in read.output or "简洁" in read.output


def test_memory_tools_reject_escape(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    ctx = ToolContext(workspace=tmp_path, state={"memory": store})
    assert MemoryReadTool().execute({"file_path": "../x.md"}, ctx).is_error
    assert MemoryWriteTool().execute(
        {"file_path": "../x.md", "content": "x"}, ctx
    ).is_error


def test_index_is_injected_into_system_prompt(tmp_path: Path) -> None:
    controller = AgentController(
        Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    )
    try:
        store = MemoryStore(tmp_path / "memory")
        store.write("user/prefs.md", CONTENT)
        controller.memory = store

        prompt = controller.build_system_prompt({})

        assert "记忆索引" in prompt
        assert "偏好" in prompt
        prompt.encode("utf-8")
    finally:
        controller.shutdown()
