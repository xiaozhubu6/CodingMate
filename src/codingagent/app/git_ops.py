"""Git operations used by slash commands.

Everything here is non-destructive: no force-push, no reset, no branch delete.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from codingagent.security.path_scope import display_path, resolve_in_workspace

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


def _stdout(workspace: Path, args: list[str], timeout: int = 60) -> tuple[bool, str]:
    """Like ``_git_ok`` but returns stdout alone, for machine-parsed output."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False, ""
    return proc.returncode == 0, proc.stdout


def _rel(workspace: Path, raw: str) -> str:
    """Path scoped to the workspace, as git expects to see it."""
    return display_path(workspace, resolve_in_workspace(workspace, raw))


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


def workspace_branch(workspace: Path) -> str:
    """Branch name for UI badges; empty when the workspace is not a git repo."""
    if not is_repository(workspace):
        return ""
    ok, out = _stdout(workspace, ["rev-parse", "--abbrev-ref", "HEAD"])
    return out.strip() if ok else ""


def prompt_section(workspace: Path) -> str:
    """Short git snapshot injected into the system prompt."""
    if not is_repository(workspace):
        return ""
    branch = workspace_branch(workspace) or "(unknown)"
    status = git_status(workspace)
    lines = [f"Git：当前分支 {branch}"]
    if status and status != "(无输出)":
        clipped = "\n".join(status.splitlines()[:40])
        lines.append("工作区变更：\n" + clipped)
    else:
        lines.append("工作区变更：无")
    return "\n".join(lines)


def list_branches(workspace: Path) -> str:
    current = current_branch(workspace)
    branches = _git(workspace, ["branch", "--format=%(refname:short)"])
    lines = []
    for name in branches.splitlines():
        lines.append(f"* {name}" if name == current else f"  {name}")
    return "\n".join(lines) or branches


def create_branch(workspace: Path, name: str, checkout: bool = True) -> str:
    ok, output = create_branch_result(workspace, name, checkout)
    return output if ok else f"创建分支失败：{output}"


def create_branch_result(workspace: Path, name: str, checkout: bool = True) -> tuple[bool, str]:
    """Boolean variant for callers that must not sniff the message text."""
    if not valid_branch_name(name):
        return False, f"非法的分支名：{name}"
    args = ["switch", "-c", name] if checkout else ["branch", name]
    return _git_ok(workspace, args)


def switch_branch(workspace: Path, name: str) -> str:
    ok, output = switch_branch_result(workspace, name)
    return output if ok else f"切换分支失败：{output}"


def switch_branch_result(workspace: Path, name: str) -> tuple[bool, str]:
    if not valid_branch_name(name):
        return False, f"非法的分支名：{name}"
    return _git_ok(workspace, ["switch", name])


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


# -- structured payloads for the web UI -------------------------------------
# The functions above return text for slash commands; these return data. Both
# drive the same git binary, so there is one source of truth for repo state.


def _nul_items(workspace: Path, args: list[str]) -> list[str]:
    ok, out = _stdout(workspace, [*args, "-z"])
    if not ok:
        return []
    return out.split("\0")


def _state_of(index: str, worktree: str) -> str:
    """One letter for the UI: A/M/D/R/C, matching the prototype's vocabulary."""
    if "U" in (index, worktree):
        return "C"
    if "?" in (index, worktree):
        return "A"
    if index == "R" or worktree == "R":
        return "R"
    if index == "A":
        return "A"
    if "D" in (index, worktree):
        return "D"
    return "M"


def status_rows(workspace: Path) -> list[dict[str, Any]]:
    """One row per changed path: {path, state, staged, orig?}."""
    rows: list[dict[str, Any]] = []
    items = _nul_items(workspace, ["status", "--porcelain", "--untracked-files=all"])
    cursor = 0
    while cursor < len(items):
        entry = items[cursor]
        cursor += 1
        if len(entry) < 4:
            continue
        index, worktree, path = entry[0], entry[1], entry[3:]
        row: dict[str, Any] = {
            "path": path,
            "state": _state_of(index, worktree),
            "staged": index not in (" ", "?"),
        }
        if index in ("R", "C") and cursor < len(items) and items[cursor]:
            row["orig"] = items[cursor]
            cursor += 1
        rows.append(row)
    return rows


def ahead_behind(workspace: Path) -> tuple[int, int]:
    """``(behind, ahead)`` against the upstream; zeros when there is none."""
    ok, out = _stdout(workspace, ["rev-list", "--count", "--left-right", "@{u}...HEAD"])
    if not ok:
        return 0, 0
    counts = out.strip().split()
    if len(counts) != 2 or not all(c.isdigit() for c in counts):
        return 0, 0
    return int(counts[0]), int(counts[1])


def log_rows(workspace: Path, limit: int = 20) -> list[dict[str, str]]:
    """Recent commits as ``{h, msg, t}`` for the source-control history list."""
    ok, out = _stdout(
        workspace,
        ["log", f"-{max(1, min(limit, 200))}", "--date=short", "--pretty=format:%h\x1f%s\x1f%ad"],
    )
    rows: list[dict[str, str]] = []
    if not ok:
        return rows
    for line in out.splitlines():
        parts = line.split("\x1f")
        if len(parts) != 3:
            continue
        rows.append({"h": parts[0], "msg": parts[1], "t": parts[2]})
    return rows


def status_payload(workspace: Path) -> dict[str, Any]:
    if not is_repository(workspace):
        return {
            "is_repo": False,
            "branch": "",
            "ahead": 0,
            "behind": 0,
            "changes": [],
            "staged": [],
            "history": [],
        }
    behind, ahead = ahead_behind(workspace)
    rows = status_rows(workspace)
    return {
        "is_repo": True,
        "branch": current_branch(workspace),
        "ahead": ahead,
        "behind": behind,
        "changes": rows,
        "staged": [r["path"] for r in rows if r["staged"]],
        "history": log_rows(workspace),
    }


def branches_payload(workspace: Path) -> dict[str, Any]:
    ok, out = _stdout(workspace, ["branch", "--format=%(refname:short)"])
    names = [name for name in out.splitlines() if name.strip()] if ok else []
    current = current_branch(workspace) if names else ""
    return {"current": current, "branches": names}


def diff_text(workspace: Path, path: str = "", base: str = "", staged: bool = False) -> str:
    args = ["diff"]
    if staged:
        args.append("--cached")
    if base:
        args.append(base)
    if path:
        args.extend(["--", _rel(workspace, path)])
    ok, out = _stdout(workspace, args)
    return out if ok else ""


def head_content(workspace: Path, path: str) -> str | None:
    """Blob at HEAD (the diff baseline), or None when untracked there."""
    rel = _rel(workspace, path).replace("\\", "/")
    ok, out = _stdout(workspace, ["show", f"HEAD:./{rel}"])
    return out if ok else None


def stage_paths(workspace: Path, paths: list[str], staged: bool) -> tuple[bool, str]:
    rels = [_rel(workspace, p) for p in paths if p]
    if not rels:
        return False, "没有指定文件"
    if staged:
        return _git_ok(workspace, ["add", "--", *rels])
    ok, tracked = _stdout(workspace, ["ls-files", "--", *rels])
    pending = [p for p in rels if ok and p in tracked.splitlines()]
    if not pending:
        return False, "这些文件不在暂存区，无需取消"
    return _git_ok(workspace, ["restore", "--staged", "--", *pending])


def commit_staged(workspace: Path, message: str) -> tuple[bool, str]:
    """Commit the index only. Returns ``(ok, short hash or reason)``."""
    if not message.strip():
        return False, "提交信息不能为空"
    ok, staged = _stdout(workspace, ["diff", "--cached", "--name-only"])
    if not ok:
        return False, "无法读取暂存区"
    if not staged.strip():
        return False, "暂存区为空 · 请先暂存文件"
    ok, output = _git_ok(workspace, ["commit", "-m", message])
    if not ok:
        return False, output
    ok, sha = _stdout(workspace, ["rev-parse", "--short", "HEAD"])
    return True, sha.strip() if ok else ""
