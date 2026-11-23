"""Tool boundary. Tools are pure functions over a workspace context."""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import MutableMapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol


@dataclass
class ToolContext:
    workspace: Path
    cancel: threading.Event = field(default_factory=threading.Event)
    progress: Callable[[str], None] | None = None
    # Session-local first, shared services second (see Engine.run_turn).
    state: MutableMapping[str, Any] = field(default_factory=dict)
    tools: Any = None
    ask_user: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    run_subagent: Callable[[str], str] | None = None
    # Per-turn sink for tools that surface a message mid-execution.
    notify: Callable[[str], None] | None = None

    def stopped(self) -> bool:
        return self.cancel.is_set()


@dataclass
class ToolResult:
    output: str
    is_error: bool = False


class Tool(Protocol):
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool

    def validate(self, args: dict[str, Any]) -> str | None:
        """Return a denial reason before the user is asked, or None."""
        ...

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        ...


class BaseTool:
    name = ""
    description = ""
    input_schema: dict[str, Any] = {"type": "object", "properties": {}}
    read_only = True

    def validate(self, args: dict[str, Any]) -> str | None:
        return None

    def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        raise NotImplementedError(self.name)


def schema(
    properties: dict[str, Any], required: list[str] | None = None
) -> dict[str, Any]:
    """Build a strict tool schema (additionalProperties false + required list)."""
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def truncate(text: str, limit: int = 30_000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n…[已截断，共 {len(text)} 字符]"


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
