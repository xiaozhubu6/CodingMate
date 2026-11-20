"""Workspace containment. Every model-supplied path passes through here."""

from __future__ import annotations

from pathlib import Path


class PathEscape(PermissionError):
    """The requested path resolves outside the workspace."""


def resolve_in_workspace(workspace: Path, raw: str) -> Path:
    """Resolve ``raw`` and refuse anything outside ``workspace``.

    ``Path.resolve`` follows symlinks, so a link pointing out of the tree is
    rejected the same way ``..`` is. Non-existent paths are fine: the parent
    chain still resolves.
    """
    root = workspace.resolve()
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    if resolved != root and not resolved.is_relative_to(root):
        raise PathEscape(f"路径越出工作区：{raw}")
    return resolved


def display_path(workspace: Path, path: Path) -> str:
    root = workspace.resolve()
    try:
        return str(path.resolve().relative_to(root))
    except ValueError:
        return str(path)
