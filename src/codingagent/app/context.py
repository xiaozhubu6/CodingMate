"""@path references: expand file mentions into prompt context."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from codingagent.security.path_scope import PathEscape, display_path, resolve_in_workspace

REFERENCE = re.compile(r"@([^\s@]+)")
REFERENCE_MARKER = "\n\n以下是用户引用的文件内容："
MAX_FILES = 10
MAX_CHARS = 60_000
MAX_FILE_CHARS = 20_000


@dataclass
class Expansion:
    text: str
    files: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def expand_references(
    workspace: Path,
    text: str,
    *,
    max_files: int = MAX_FILES,
    max_chars: int = MAX_CHARS,
) -> Expansion:
    """Append the contents of every existing ``@path`` to the prompt.

    The visible user message stays as typed; only what reaches the model grows.
    """
    expansion = Expansion(text=text)
    sections: list[str] = []
    budget = max_chars

    for raw in REFERENCE.findall(text):
        if len(expansion.files) >= max_files:
            expansion.problems.append(f"引用文件超过 {max_files} 个，已忽略其余")
            break
        if "://" in raw:
            continue
        try:
            path = resolve_in_workspace(workspace, raw)
        except PathEscape:
            expansion.problems.append(f"{raw}：路径越出工作区")
            continue
        if not path.exists():
            expansion.problems.append(f"{raw}：文件不存在")
            continue
        if path.is_dir():
            expansion.problems.append(f"{raw}：这是目录")
            continue
        try:
            raw_bytes = path.read_bytes()
        except OSError as exc:
            expansion.problems.append(f"{raw}：{exc}")
            continue
        if b"\x00" in raw_bytes[:8192]:
            expansion.problems.append(f"{raw}：二进制文件")
            continue
        content = raw_bytes.decode("utf-8", "replace")
        if len(content) > MAX_FILE_CHARS:
            content = content[:MAX_FILE_CHARS] + "\n…[已截断]"
        if len(content) > budget:
            expansion.problems.append(f"{raw}：超出上下文预算，已跳过")
            break
        budget -= len(content)
        relative = display_path(workspace, path)
        sections.append(f"### {relative}\n```\n{content}\n```")
        expansion.files.append(relative)

    if sections:
        expansion.text = (
            text
            + REFERENCE_MARKER
            + "\n\n"
            + "\n\n".join(sections)
        )
    return expansion


def strip_reference_context(text: str) -> str:
    """What the user actually typed, for display and export."""
    return text.split(REFERENCE_MARKER, 1)[0]
