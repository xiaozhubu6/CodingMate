from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from codingagent.app.git_ops import (
    create_branch,
    current_branch,
    git_commit,
    list_branches,
    pr_draft,
    switch_branch,
    valid_branch_name,
)


def run(workspace: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=workspace, check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    run(tmp_path, "init")
    run(tmp_path, "config", "user.email", "test@example.com")
    run(tmp_path, "config", "user.name", "Test")
    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    run(tmp_path, "add", "-A")
    run(tmp_path, "commit", "-m", "first commit")
    (tmp_path / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    run(tmp_path, "add", "-A")
    run(tmp_path, "commit", "-m", "second commit")
    return tmp_path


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
