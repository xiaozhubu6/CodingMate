"""Directory names skipped by file tree, search, Glob and Grep."""

from __future__ import annotations

from pathlib import Path

SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".idea",
        ".vscode",
        "target",
        ".next",
        "coverage",
        ".tox",
        ".npm-cache",
    }
)


def is_skipped_path(path: Path, base: Path | None = None) -> bool:
    candidate = path
    if base is not None:
        try:
            candidate = path.relative_to(base)
        except ValueError:
            try:
                candidate = path.resolve().relative_to(base.resolve())
            except ValueError:
                candidate = path
    return any(part in SKIP_DIR_NAMES for part in candidate.parts)
