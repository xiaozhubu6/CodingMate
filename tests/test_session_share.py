from __future__ import annotations

from pathlib import Path

import pytest

from codingagent.engine.session import Session, SessionStore
from codingagent.models import Block, Message


def _session(workspace: Path) -> Session:
    session = Session.new(workspace)
    session.title = "可共享的会话"
    session.messages = [
        Message.user_text("帮我看下这个函数"),
        Message(
            role="assistant",
            blocks=[Block(type="text", text="函数逻辑没问题，但缺少类型标注。")],
        ),
    ]
    return session


def test_share_then_import_roundtrip(tmp_path: Path) -> None:
    source_ws = tmp_path / "project-a"
    target_ws = tmp_path / "project-b"
    source_ws.mkdir()
    target_ws.mkdir()
    source_store = SessionStore(root=tmp_path / "store-a")
    target_store = SessionStore(root=tmp_path / "store-b")

    session = _session(source_ws)
    bundle = source_store.portable_text(session)
    imported = target_store.import_session(target_ws, bundle)

    assert imported.id != session.id
    assert imported.workspace == str(target_ws.resolve())
    assert imported.forked_from == session.id
    assert imported.title == "可共享的会话"
    assert imported.messages[0].text() == "帮我看下这个函数"
    # It is a real, reloadable session in the target store.
    reloaded = target_store.load(target_ws, imported.id)
    assert reloaded is not None and len(reloaded.messages) == 2


def test_import_file_and_save(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    store = SessionStore(root=tmp_path / "store")
    session = _session(workspace)
    bundle_path = tmp_path / "bundle.jsonl"
    store.share(session, bundle_path)

    imported = store.import_file(workspace, bundle_path)
    assert imported.title == "可共享的会话"
    assert (store.session_dir(workspace) / f"{imported.id}.jsonl").is_file()


def test_import_renamed_title(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    store = SessionStore(root=tmp_path / "store")
    bundle = store.portable_text(_session(workspace))

    imported = store.import_session(workspace, bundle, title="新名字")
    assert imported.title == "新名字"


def test_import_garbage_raises(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    store = SessionStore(root=tmp_path / "store")
    with pytest.raises(ValueError):
        store.import_session(workspace, "not json at all\n")
