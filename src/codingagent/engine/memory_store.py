"""Per-workspace memory store.

Layout mirrors claw-code: ``~/.codingagent/projects/<hash>/memory/`` with one
markdown file per entry, each carrying name/description/type frontmatter. The
generated ``MEMORY.md`` index is injected into the system prompt.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

INDEX_NAME = "MEMORY.md"
INDEX_MAX_LINES = 200
MAX_BYTES = 10 * 1024 * 1024
MEMORY_TYPES = ("user", "feedback", "project", "reference")
NAME_PATTERN = re.compile(r"^[^/\\]+$")


class MemoryError(ValueError):
    pass


@dataclass(frozen=True)
class MemoryEntry:
    name: str
    description: str
    type: str
    path: Path


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    header = text[3:end].strip()
    body = text[end + 4 :].lstrip("\n")
    meta: dict[str, str] = {}
    for line in header.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip().lower()] = value.strip().strip("\"'")
    return meta, body


class MemoryStore:
    def __init__(self, root: Path):
        self.root = root

    @classmethod
    def for_workspace(cls, workspace: Path, base: Path | None = None) -> "MemoryStore":
        digest = hashlib.sha1(str(workspace.resolve()).encode()).hexdigest()[:12]
        if base is None:
            from codingagent.app.paths import projects_dir

            base = projects_dir()
        return cls(base / digest / "memory")

    # -- paths -------------------------------------------------------------

    def resolve(self, file_path: str) -> Path:
        raw = Path(file_path.replace("\\", "/"))
        if raw.is_absolute() or ".." in raw.parts:
            raise MemoryError(f"非法的记忆路径：{file_path}")
        target = (self.root / raw).resolve()
        if target == self.root or not target.is_relative_to(self.root):
            raise MemoryError(f"路径越出记忆目录：{file_path}")
        if target.exists() and target.is_symlink():
            raise MemoryError(f"拒绝写入符号链接：{file_path}")
        return target

    # -- operations --------------------------------------------------------

    def read(self, file_path: str) -> str:
        target = self.resolve(file_path)
        if not target.is_file():
            raise MemoryError(f"记忆文件不存在：{file_path}")
        if target.stat().st_size > MAX_BYTES:
            raise MemoryError("记忆文件过大")
        return target.read_text(encoding="utf-8", errors="replace")

    def write(self, file_path: str, content: str) -> str:
        if len(content.encode("utf-8")) > MAX_BYTES:
            raise MemoryError("内容过大")
        target = self.resolve(file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        kind = "update" if target.exists() else "create"
        target.write_text(content, encoding="utf-8")
        self.rebuild_index()
        return kind

    def entries(self) -> list[MemoryEntry]:
        if not self.root.is_dir():
            return []
        entries: list[MemoryEntry] = []
        for path in sorted(self.root.rglob("*.md")):
            if path.name == INDEX_NAME or path.is_symlink():
                continue
            try:
                meta, _ = _split_frontmatter(path.read_text(encoding="utf-8"))
            except OSError:
                continue
            entries.append(
                MemoryEntry(
                    name=meta.get("name") or path.stem,
                    description=meta.get("description", ""),
                    type=meta.get("type", "reference"),
                    path=path,
                )
            )
        return entries

    def index_markdown(self) -> str:
        entries = self.entries()
        if not entries:
            return ""
        lines = ["# 记忆索引"]
        for entry in entries:
            relative = entry.path.relative_to(self.root)
            label = f"{entry.name}（{entry.type}）"
            if entry.description:
                label += f"：{entry.description}"
            lines.append(f"- {label} — {relative}")
            if len(lines) >= INDEX_MAX_LINES:
                break
        return "\n".join(lines)

    def rebuild_index(self) -> None:
        if not self.root.is_dir():
            return
        markdown = self.index_markdown()
        if markdown:
            (self.root / INDEX_NAME).write_text(markdown + "\n", encoding="utf-8")
