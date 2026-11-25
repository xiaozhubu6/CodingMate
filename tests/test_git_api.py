"""Tests for the /api/git/* endpoints added for the source-control panel.

Only `controller.workspace` and `bridge.running` are needed here, so the stub
stays tiny; the git behaviour itself is exercised against a real temp repo.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge

TOKEN = "secret-token"


class StubController:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.state: dict[str, Any] = {}


@pytest.fixture()
def client(tmp_path: Path):
    bridge = ServerBridge(StubController(tmp_path))
    app = create_app(bridge, TOKEN)
    with TestClient(app) as c:
        yield c, bridge, tmp_path


def run(workspace: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=workspace, check=True, capture_output=True, text=True
    )
    return proc.stdout.strip()


def make_repo(workspace: Path) -> Path:
    run(workspace, "init")
    run(workspace, "config", "user.email", "test@example.com")
    run(workspace, "config", "user.name", "Test")
    (workspace / "a.txt").write_text("one\n", encoding="utf-8")
    run(workspace, "add", "-A")
    run(workspace, "commit", "-m", "first commit")
    return workspace


def get(c: TestClient, path: str) -> dict[str, Any]:
    res = c.get(path, headers={"X-API-Token": TOKEN})
    assert res.status_code == 200, res.text
    return res.json()


def post(c: TestClient, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    res = c.post(path, json=body, headers={"X-API-Token": TOKEN})
    return res.status_code, res.json()


def test_git_routes_require_token(client) -> None:
    c, _, _ = client
    assert c.get("/api/git/status").status_code == 401
    assert c.post("/api/git/commit", json={"message": "x"}).status_code == 401


def test_status_reports_branch_changes_and_history(client) -> None:
    c, _, repo = client
    make_repo(repo)
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    (repo / "new.md").write_text("hi\n", encoding="utf-8")

    data = get(c, "/api/git/status")

    assert data["is_repo"] is True
    assert data["branch"] == run(repo, "rev-parse", "--abbrev-ref", "HEAD")
    states = {row["path"]: (row["state"], row["staged"]) for row in data["changes"]}
    assert states["a.txt"] == ("M", False)
    assert states["new.md"] == ("A", False)
    assert [row["msg"] for row in data["history"]] == ["first commit"]


def test_clean_repo_reports_no_changes(client) -> None:
    c, _, repo = client
    make_repo(repo)

    data = get(c, "/api/git/status")

    assert data["changes"] == []
    assert data["staged"] == []


def test_stage_then_commit_returns_real_hash(client) -> None:
    c, _, repo = client
    make_repo(repo)
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8")

    code, _ = post(c, "/api/git/stage", {"path": "a.txt", "staged": True})
    assert code == 200
    assert get(c, "/api/git/status")["staged"] == ["a.txt"]

    code, body = post(c, "/api/git/commit", {"message": "feat: 两行"})
    assert code == 200, body
    assert body["hash"] == run(repo, "rev-parse", "--short", "HEAD")

    after = get(c, "/api/git/status")
    assert after["changes"] == []
    assert after["history"][0]["msg"] == "feat: 两行"


def test_unstage_drops_path_from_staged_list(client) -> None:
    c, _, repo = client
    make_repo(repo)
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    post(c, "/api/git/stage", {"path": "a.txt", "staged": True})

    code, _ = post(c, "/api/git/stage", {"path": "a.txt", "staged": False})

    assert code == 200
    data = get(c, "/api/git/status")
    assert data["staged"] == []
    assert data["changes"][0]["path"] == "a.txt"


def test_commit_without_staged_changes_is_rejected(client) -> None:
    c, _, repo = client
    make_repo(repo)

    code, body = post(c, "/api/git/commit", {"message": "空提交"})

    assert code == 400
    assert "暂存区" in body["detail"]


def test_head_content_is_the_diff_baseline(client) -> None:
    c, _, repo = client
    make_repo(repo)
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8")

    assert get(c, "/api/git/head?path=a.txt")["content"] == "one\n"
    assert get(c, "/api/git/head?path=untracked.md")["content"] is None

    assert get(c, "/api/git/diff?path=a.txt")["diff"].count("+two") == 1


def test_branch_create_and_switch(client) -> None:
    c, _, repo = client
    make_repo(repo)

    code, body = post(c, "/api/git/branches", {"name": "fix/demo", "checkout": True})
    assert code == 200, body
    assert get(c, "/api/git/status")["branch"] == "fix/demo"

    code, body = post(c, "/api/git/switch", {"name": "no/such/branch!"})
    assert code == 400

    data = get(c, "/api/git/branches")
    assert data["current"] == "fix/demo"
    assert "fix/demo" in data["branches"]


def test_paths_outside_workspace_are_refused(client) -> None:
    c, _, repo = client
    make_repo(repo)

    assert c.get("/api/git/diff?path=../secret", headers={"X-API-Token": TOKEN}).status_code == 403
    assert c.get(
        "/api/git/head?path=../../etc/hosts", headers={"X-API-Token": TOKEN}
    ).status_code == 403
    code, _ = post(c, "/api/git/stage", {"path": "../escape.txt", "staged": True})
    assert code == 403


def test_non_repository_workspace(client) -> None:
    c, _, repo = client  # tmp_path without git init

    assert get(c, "/api/git/status")["is_repo"] is False
    assert get(c, "/api/git/log")["history"] == []

    code, body = post(c, "/api/git/stage", {"path": "a.txt", "staged": True})
    assert code == 409
    assert "不是 git 仓库" in body["detail"]


def test_writes_blocked_while_a_turn_runs(client) -> None:
    c, bridge, repo = client
    make_repo(repo)
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    post(c, "/api/git/stage", {"path": "a.txt", "staged": True})
    bridge.running = True

    code, body = post(c, "/api/git/switch", {"name": "main"})
    assert code == 409
    assert "运行中" in body["detail"]

    code, _ = post(c, "/api/git/branches", {"name": "topic"})
    assert code == 409
