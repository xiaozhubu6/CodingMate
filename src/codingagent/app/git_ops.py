"""Git operations used by slash commands.

Everything here is non-destructive: no force-push, no reset, no branch delete.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def _git(workspace: Path, args: list[str], timeout: int = 60) -> str:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return "找不到 git 命令"
    except subprocess.TimeoutExpired:
        return "git 命令超时"
    if proc.returncode != 0 and proc.stderr.strip():
        return proc.stderr.strip()
    return proc.stdout.strip() or "(无输出)"


def _git_ok(workspace: Path, args: list[str], timeout: int = 60) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, output or "(无输出)"


def valid_branch_name(name: str) -> bool:
    return bool(BRANCH_PATTERN.match(name)) and ".." not in name


def git_diff(workspace: Path) -> str:
    stat = _git(workspace, ["diff", "--stat"])
    diff = _git(workspace, ["diff"])
    return f"{stat}\n\n{diff}"


def git_status(workspace: Path) -> str:
    return _git(workspace, ["status", "--short"])


def git_commit(workspace: Path, message: str) -> str:
    """Stage everything and commit. Called only from an explicit user command."""
    staged = _git(workspace, ["add", "-A"])
    if staged.startswith(("fatal", "error")):
        return staged
    return _git(workspace, ["commit", "-m", message])


def current_branch(workspace: Path) -> str:
    return _git(workspace, ["rev-parse", "--abbrev-ref", "HEAD"])


def list_branches(workspace: Path) -> str:
    current = current_branch(workspace)
    branches = _git(workspace, ["branch", "--format=%(refname:short)"])
    lines = []
    for name in branches.splitlines():
        lines.append(f"* {name}" if name == current else f"  {name}")
    return "\n".join(lines) or branches


def create_branch(workspace: Path, name: str, checkout: bool = True) -> str:
    if not valid_branch_name(name):
        return f"非法的分支名：{name}"
    if checkout:
        ok, output = _git_ok(workspace, ["switch", "-c", name])
    else:
        ok, output = _git_ok(workspace, ["branch", name])
    return output if ok else f"创建分支失败：{output}"


def switch_branch(workspace: Path, name: str) -> str:
    if not valid_branch_name(name):
        return f"非法的分支名：{name}"
    ok, output = _git_ok(workspace, ["switch", name])
    return output if ok else f"切换分支失败：{output}"


def base_branch(workspace: Path, preferred: str = "main") -> str:
    for candidate in (preferred, "master", "develop"):
        ok, _ = _git_ok(workspace, ["rev-parse", "--verify", "--quiet", candidate])
        if ok:
            return candidate
    return "HEAD~1"


def _commits(workspace: Path, base: str, limit: int = 20) -> str:
    return _git(workspace, ["log", f"{base}..HEAD", "--oneline", f"-{limit}"])


def _diffstat(workspace: Path, base: str) -> str:
    return _git(workspace, ["diff", "--stat", f"{base}...HEAD"])


def is_repository(workspace: Path) -> bool:
    ok, _ = _git_ok(workspace, ["rev-parse", "--is-inside-work-tree"])
    return ok


def pr_draft(workspace: Path, base: str = "") -> str:
    if not is_repository(workspace):
        return "当前工作区不是 git 仓库"
    base = base or base_branch(workspace)
    commits = _commits(workspace, base)
    stat = _diffstat(workspace, base)
    return "\n".join(
        [
            "## 概要",
            "",
            commits,
            "",
            "## 变更",
            "",
            "```",
            stat,
            "```",
            "",
            "## 验证",
            "",
            "（尚未记录）",
        ]
    )


def gh_available() -> bool:
    return shutil.which("gh") is not None


def create_pr(workspace: Path, title: str, body: str = "", base: str = "") -> str:
    if not is_repository(workspace):
        return "当前工作区不是 git 仓库"
    if not gh_available():
        return (
            "找不到 gh 命令，无法直接创建 PR。下面是可粘贴的标题和正文：\n\n"
            f"标题：{title}\n\n{body or pr_draft(workspace, base)}"
        )
    args = ["pr", "create", "--title", title, "--body", body or pr_draft(workspace, base)]
    if base:
        args.extend(["--base", base])
    ok, output = _git_ok(workspace, args, timeout=120)
    return output if ok else f"创建 PR 失败：{output}"


def list_issues(workspace: Path, limit: int = 10) -> str:
    if not gh_available():
        return "找不到 gh 命令，无法列出 issue"
    ok, output = _git_ok(
        workspace,
        ["issue", "list", "--limit", str(limit), "--json", "number,title,state"],
        timeout=60,
    )
    if not ok:
        return f"读取 issue 失败：{output}"
    return output
