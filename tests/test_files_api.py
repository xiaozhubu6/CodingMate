"""Tests for workspace file operations and chat attachment endpoints.

Both features share the same stub: only `controller.workspace` and the
attachment hand-off (`attach` / `send`) matter here.
"""

from __future__ import annotations

import base64
import queue
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import codingagent.server.api as api_module
from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge

TOKEN = "secret-token"
# 1x1 transparent PNG
PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwA"
    "ChwGA60e6kgAAAABJRU5ErkJggg=="
)


class StubController:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.state: dict[str, Any] = {}
        self.sent: queue.Queue[tuple[str, list[Any]]] = queue.Queue()

    def attach(self, path: str) -> dict[str, str]:
        return {"media_path": str(path)}

    def send(self, text: str, *, sink: Any, approvals: Any, cancel: Any, attachments: Any = None) -> None:
        self.sent.put((text, list(attachments or [])))


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(api_module, "_ATTACH_DIR", tmp_path / "attachments")
    controller = StubController(tmp_path)
    bridge = ServerBridge(controller)
    app = create_app(bridge, TOKEN)
    with TestClient(app) as client:
        client.headers.update({"x-api-token": TOKEN})
        yield client, controller, tmp_path


# -- file operations -------------------------------------------------------


def test_create_file_and_directory(env):
    client, _, root = env
    r = client.post("/api/files/create", json={"path": "pkg/notes.txt", "kind": "file"})
    assert r.status_code == 200, r.text
    assert (root / "pkg/notes.txt").is_file()

    r = client.post("/api/files/create", json={"path": "pkg/sub", "kind": "dir"})
    assert r.status_code == 200, r.text
    assert (root / "pkg/sub").is_dir()

    r = client.post("/api/files/create", json={"path": "pkg/notes.txt", "kind": "file"})
    assert r.status_code == 409


def test_create_rejects_escape_and_git(env):
    client, _, root = env
    r = client.post("/api/files/create", json={"path": "../evil.txt", "kind": "file"})
    assert r.status_code == 403
    assert not (root.parent / "evil.txt").exists()

    r = client.post("/api/files/create", json={"path": ".git/hook.sh", "kind": "file"})
    assert r.status_code == 400


def test_rename_file(env):
    client, _, root = env
    (root / "old.txt").write_text("x", encoding="utf-8")
    r = client.post("/api/files/rename", json={"path": "old.txt", "new_path": "new/name.txt"})
    assert r.status_code == 200, r.text
    assert not (root / "old.txt").exists()
    assert (root / "new/name.txt").read_text(encoding="utf-8") == "x"

    (root / "taken.txt").write_text("y", encoding="utf-8")
    r = client.post("/api/files/rename", json={"path": "new/name.txt", "new_path": "taken.txt"})
    assert r.status_code == 409

    r = client.post("/api/files/rename", json={"path": "ghost.txt", "new_path": "x.txt"})
    assert r.status_code == 404


def test_delete_file_and_tree(env):
    client, _, root = env
    (root / "a.txt").write_text("x", encoding="utf-8")
    (root / "dir/inner").mkdir(parents=True)
    (root / "dir/inner/b.txt").write_text("y", encoding="utf-8")

    r = client.post("/api/files/delete", json={"path": "a.txt"})
    assert r.status_code == 200
    assert not (root / "a.txt").exists()

    r = client.post("/api/files/delete", json={"path": "dir"})
    assert r.status_code == 200
    assert not (root / "dir").exists()

    r = client.post("/api/files/delete", json={"path": ""})
    assert r.status_code == 400
    r = client.post("/api/files/delete", json={"path": "missing.txt"})
    assert r.status_code == 404


def test_search_content_and_filenames(env):
    client, _, root = env
    (root / "src").mkdir()
    (root / "src/app.py").write_text("x = 1\nneedle_here = 2\n", encoding="utf-8")
    (root / "README.md").write_text("NEEDLE in upper case\n", encoding="utf-8")
    (root / "needle-name.txt").write_text("unrelated\n", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git/config").write_text("needle\n", encoding="utf-8")
    (root / "blob.bin").write_bytes(b"\x00needle")

    r = client.get("/api/files/search", params={"q": "needle"})
    assert r.status_code == 200, r.text
    matches = {(m["path"], m["line"]) for m in r.json()["matches"]}
    assert ("src/app.py", 2) in matches
    assert ("README.md", 1) in matches
    assert ("needle-name.txt", 0) in matches  # filename-only hit
    assert all(".git" not in path for path, _ in matches)
    assert all("blob.bin" not in path for path, _ in matches)

    assert client.get("/api/files/search", params={"q": "  "}).json()["matches"] == []


# -- attachments -----------------------------------------------------------


def test_attach_media_then_send(env):
    client, controller, root = env
    r = client.post(
        "/api/attach",
        json={"name": "dot.png", "kind": "media", "data": "data:image/png;base64," + PNG_B64},
    )
    assert r.status_code == 200, r.text
    attachment_id = r.json()["id"]

    stored = list((root / "attachments").iterdir())
    assert len(stored) == 1 and stored[0].suffix == ".png"
    assert stored[0].stat().st_size == len(base64.b64decode(PNG_B64))

    r = client.post("/api/send", json={"text": "看看这张图", "attachments": [attachment_id]})
    assert r.status_code == 200, r.text
    text, blocks = controller.sent.get(timeout=2)
    assert text == "看看这张图"
    assert len(blocks) == 1
    assert blocks[0]["media_path"] == str(stored[0])


def test_attach_text_is_inlined_then_send(env):
    client, controller, _ = env
    r = client.post(
        "/api/attach",
        json={"name": "notes.txt", "kind": "text", "data": "a=1\nb=2"},
    )
    assert r.status_code == 200, r.text
    attachment_id = r.json()["id"]

    r = client.post("/api/send", json={"text": "解释一下", "attachments": [attachment_id]})
    assert r.status_code == 200, r.text
    text, blocks = controller.sent.get(timeout=2)
    assert blocks == []
    assert "解释一下" in text
    assert '<attachment name="notes.txt">' in text
    assert "a=1\nb=2" in text


def test_attach_rejects_bad_type_and_stale_id(env):
    client, _, _ = env
    r = client.post(
        "/api/attach",
        json={"name": "x.exe", "kind": "media", "data": PNG_B64},
    )
    assert r.status_code == 400

    r = client.post("/api/send", json={"text": "hi", "attachments": ["nope"]})
    assert r.status_code == 400

    r = client.post("/api/attach", json={"name": "b.txt", "kind": "text", "data": 5})
    assert r.status_code == 422
