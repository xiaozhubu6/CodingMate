"""Workspace validation."""

from __future__ import annotations

from pathlib import Path


class WorkspaceError(ValueError):
    pass


def open_workspace(raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.exists():
        raise WorkspaceError(f"目录不存在：{path}")
    if not path.is_dir():
        raise WorkspaceError(f"不是目录：{path}")
    return path.resolve()


def is_git_repo(workspace: Path) -> bool:
    return (workspace / ".git").exists()
