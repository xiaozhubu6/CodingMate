"""Project memory files (CLAUDE.md / CLAW.md / AGENTS.md)."""

from __future__ import annotations

from pathlib import Path

MEMORY_FILES = ("CLAUDE.md", "CLAW.md", "AGENTS.md")


def discover(workspace: Path) -> list[Path]:
    """Collect root instruction files, walking up to the git root.

    Order is fixed so the rendered prompt is deterministic; a file found closer
    to the workspace wins over a same-named file further up.
    """
    found: dict[str, Path] = {}
    current = workspace.resolve()
    while True:
        for name in MEMORY_FILES:
            candidate = current / name
            if candidate.is_file() and name not in found:
                found[name] = candidate
        if (current / ".git").exists() or current.parent == current:
            break
        current = current.parent
    return [found[name] for name in MEMORY_FILES if name in found]


def build_section(workspace: Path) -> str:
    files = discover(workspace)
    if not files:
        return ""
    parts = ["# 项目记忆"]
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if text:
            parts.append(f"## {path.name}\n\n{text}")
    return "\n\n".join(parts) if len(parts) > 1 else ""
