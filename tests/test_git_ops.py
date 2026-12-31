from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from codingagent.app.git_ops import (
    prompt_section,
    workspace_branch,
    ahead_behind,
    create_branch,
    current_branch,
    git_commit,
    head_content,
    list_branches,
    log_rows,
    pr_draft,
    stage_paths,
    status_payload,
    status_rows,
    switch_branch,
    valid_branch_name,
)


def run(workspace: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=workspace, check=True, capture_output=True)


def init_repo(workspace: Path) -> Path:
    workspace.mkdir(parents=True, exist_ok=True)
    run(workspace, "init")
    run(workspace, "config", "user.email", "test@example.com")
    run(workspace, "config", "user.name", "Test")
    (workspace / "a.txt").write_text("one\n", encoding="utf-8")
    run(workspace, "add", "-A")
    run(workspace, "commit", "-m", "first commit")
    (workspace / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    run(workspace, "add", "-A")
    run(workspace, "commit", "-m", "second commit")
    return workspace


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    return init_repo(tmp_path)


def test_branch_name_validation() -> None:
    assert valid_branch_name("feature/login")
    assert not valid_branch_name("../evil")
    assert not valid_branch_name("-rf")
    assert not valid_branch_name("has space")


def test_commit_and_branch_workflow(repo: Path) -> None:
    (repo / "c.txt").write_text("three\n", encoding="utf-8")
    assert "third commit" in git_commit(repo, "third commit")

    assert "失败" not in create_branch(repo, "feature/demo")
    assert current_branch(repo) == "feature/demo"
    assert "feature/demo" in list_branches(repo)


def test_switch_branch(repo: Path) -> None:
    original = current_branch(repo)
    create_branch(repo, "topic")
    assert current_branch(repo) == "topic"

    switch_branch(repo, original)

    assert current_branch(repo) == original


def test_invalid_branch_is_rejected(repo: Path) -> None:
    assert "非法" in create_branch(repo, "../bad")
    assert "非法" in switch_branch(repo, "--force")


def test_pr_draft_contains_commits(repo: Path) -> None:
    create_branch(repo, "feature/pr")
    (repo / "b.txt").write_text("x\n", encoding="utf-8")
    run(repo, "add", "-A")
    run(repo, "commit", "-m", "add b file")

    draft = pr_draft(repo, base="HEAD~1")

    assert "## 概要" in draft
    assert "add b file" in draft
    assert "b.txt" in draft


def test_status_rows_splits_staged_and_worktree(repo: Path) -> None:
    (repo / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    (repo / "u.txt").write_text("new\n", encoding="utf-8")
    run(repo, "add", "a.txt")

    rows = {row["path"]: row for row in status_rows(repo)}

    assert rows["a.txt"]["staged"] is True
    assert rows["u.txt"]["state"] == "A" and rows["u.txt"]["staged"] is False


def test_status_rows_reports_rename_with_original(repo: Path) -> None:
    run(repo, "mv", "a.txt", "renamed.txt")

    row = status_rows(repo)[0]

    assert row["path"] == "renamed.txt"
    assert row["state"] == "R"
    assert row["orig"] == "a.txt"


def test_log_rows_shape(repo: Path) -> None:
    rows = log_rows(repo)

    assert [r["msg"] for r in rows] == ["second commit", "first commit"]
    assert all(r["h"] and r["t"] for r in rows)


def test_head_content_and_missing_blob(repo: Path) -> None:
    assert head_content(repo, "a.txt") == "one\ntwo\n"
    assert head_content(repo, "nope.txt") is None


def test_stage_paths_rejects_untracked_unstage(repo: Path) -> None:
    (repo / "u.txt").write_text("new\n", encoding="utf-8")

    ok, output = stage_paths(repo, ["u.txt"], staged=False)

    assert ok is False
    assert "不在暂存区" in output


def test_status_payload_reports_ahead_behind(tmp_path: Path) -> None:
    work = init_repo(tmp_path / "work")
    remote = tmp_path / "remote.git"
    run(work, "clone", "--bare", str(work), str(remote))
    run(work, "remote", "add", "origin", str(remote))
    branch = current_branch(work)
    run(work, "push", "-u", "origin", branch)
    run(work, "commit", "--allow-empty", "-m", "local only")

    assert ahead_behind(work) == (0, 1)

    payload = status_payload(work)
    assert payload["is_repo"] is True
    assert payload["ahead"] == 1
    assert payload["behind"] == 0

    run(work, "reset", "--hard", f"origin/{branch}")
    assert status_payload(work)["ahead"] == 0


def test_workspace_branch_and_prompt_section(tmp_path: Path) -> None:
    assert workspace_branch(tmp_path) == ""
    assert prompt_section(tmp_path) == ""
    repo = init_repo(tmp_path / "repo")
    branch = workspace_branch(repo)
    assert branch
    section = prompt_section(repo)
    assert f"当前分支 {branch}" in section
