from __future__ import annotations

from pathlib import Path

from codingagent.engine.session import Session, SessionStore
from codingagent.models import Block, Message, Usage


def test_roundtrip_preserves_blocks(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    session = Session.new(tmp_path)
    session.messages = [
        Message.user_text("hi"),
        Message(
            role="assistant",
            blocks=[
                Block(type="thinking", thinking="why", signature="sig"),
                Block(type="text", text="answer"),
                Block(type="tool_use", id="c1", name="Read", input={"path": "a"}),
            ],
        ),
        Message.tool_results([Block.tool_result_block("c1", "contents")]),
    ]
    session.usage = Usage(input_tokens=5, output_tokens=2)
    store.save(session)

    loaded = store.load(tmp_path, session.id)

    assert loaded is not None
    assert loaded.workspace == str(tmp_path.resolve())
    assert loaded.usage.input_tokens == 5
    assert loaded.messages[1].blocks[0].signature == "sig"
    assert loaded.messages[1].blocks[2].input == {"path": "a"}
    assert loaded.messages[2].blocks[0].content == "contents"


def test_attachments_survive_roundtrip(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    session = Session.new(tmp_path)
    session.messages = [
        Message(
            role="user",
            blocks=[
                Block.text_block("look"),
                Block(
                    type="image",
                    media_path="/tmp/a.png",
                    media_type="image/png",
                ),
            ],
        )
    ]
    store.save(session)

    loaded = store.load(tmp_path, session.id)

    assert loaded is not None
    assert loaded.messages[0].blocks[1].media_path == "/tmp/a.png"
    assert loaded.messages[0].blocks[1].media_type == "image/png"


def test_list_is_scoped_to_the_workspace(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    workspace_a = tmp_path / "a"
    workspace_b = tmp_path / "b"
    workspace_a.mkdir()
    workspace_b.mkdir()

    first = Session.new(workspace_a)
    first.title = "alpha"
    store.save(first)
    store.save(Session.new(workspace_b))

    listed = store.list(workspace_a)

    assert len(listed) == 1
    assert listed[0]["title"] == "alpha"


def test_delete_removes_the_file(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    session = Session.new(tmp_path)
    store.save(session)

    store.delete(tmp_path, session.id)

    assert store.load(tmp_path, session.id) is None
    assert store.list(tmp_path) == []


def test_clear_removes_only_given_workspace(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    workspace_a = tmp_path / "a"
    workspace_b = tmp_path / "b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    store.save(Session.new(workspace_a))
    store.save(Session.new(workspace_a))
    keep = Session.new(workspace_b)
    store.save(keep)

    removed = store.clear(workspace_a)

    assert removed == 2
    assert store.list(workspace_a) == []
    assert [s["id"] for s in store.list(workspace_b)] == [keep.id]
    # 目录不存在时返回 0 而不是报错。
    assert store.clear(tmp_path / "missing") == 0


def test_search_matches_title_and_message_text(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    titled = Session.new(tmp_path)
    titled.title = "登录 bug"
    store.save(titled)

    with_text = Session.new(tmp_path)
    with_text.title = "别的"
    with_text.messages = [Message.user_text("修复 auth.py 的 token 刷新")]
    store.save(with_text)

    by_title = store.search(tmp_path, "登录")
    by_text = store.search(tmp_path, "token 刷新")

    assert [meta["id"] for meta in by_title] == [titled.id]
    assert [meta["id"] for meta in by_text] == [with_text.id]
    assert "token" in by_text[0]["match"]


def test_search_empty_query_lists_everything(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    store.save(Session.new(tmp_path))
    store.save(Session.new(tmp_path))
    assert len(store.search(tmp_path, "")) == 2


def test_rename_persists_title(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    session = Session.new(tmp_path)
    store.save(session)

    assert store.rename(tmp_path, session.id, "新标题")
    loaded = store.load(tmp_path, session.id)

    assert loaded is not None
    assert loaded.title == "新标题"


def test_export_markdown_contains_transcript(tmp_path: Path) -> None:
    store = SessionStore(root=tmp_path / "store")
    session = Session.new(tmp_path)
    session.title = "调试"
    session.messages = [
        Message.user_text("修 bug"),
        Message(
            role="assistant",
            blocks=[
                Block(type="thinking", thinking="先看看", signature=None),
                Block(type="text", text="好的"),
                Block(type="tool_use", id="c1", name="Read", input={"path": "a.py"}),
            ],
        ),
    ]

    markdown = store.export_markdown(session)
    target = store.export(session, tmp_path / "out.md")

    assert "# 调试" in markdown
    assert "修 bug" in markdown
    assert "先看看" in markdown
    assert "调用 Read" in markdown
    assert target.read_text(encoding="utf-8") == markdown
