"""Shared data types used by every layer.

Nothing here depends on another layer. The block/message shape mirrors the
Anthropic Messages wire format closely enough that provider conversion stays
mechanical.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["user", "assistant"]
BlockType = Literal[
    "text", "thinking", "tool_use", "tool_result", "image", "document"
]


@dataclass(slots=True)
class Block:
    type: BlockType
    text: str = ""
    thinking: str = ""
    signature: str | None = None
    id: str = ""
    name: str = ""
    input: dict[str, Any] = field(default_factory=dict)
    content: str = ""
    is_error: bool = False
    # Attachments: stored by path, encoded at request time so session files
    # stay small.
    media_path: str = ""
    media_type: str = ""

    @classmethod
    def text_block(cls, text: str) -> "Block":
        return cls(type="text", text=text)

    @classmethod
    def tool_result_block(
        cls, tool_use_id: str, content: str, is_error: bool = False
    ) -> "Block":
        return cls(
            type="tool_result", id=tool_use_id, content=content, is_error=is_error
        )


@dataclass(slots=True)
class Message:
    role: Role
    blocks: list[Block] = field(default_factory=list)

    @classmethod
    def user_text(cls, text: str) -> "Message":
        return cls(role="user", blocks=[Block.text_block(text)])

    @classmethod
    def tool_results(cls, blocks: list[Block]) -> "Message":
        return cls(role="user", blocks=blocks)

    def text(self) -> str:
        return "".join(b.text for b in self.blocks if b.type == "text")


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_input_tokens += other.cache_read_input_tokens
        self.cache_creation_input_tokens += other.cache_creation_input_tokens

    def as_dict(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_input_tokens": self.cache_read_input_tokens,
            "cache_creation_input_tokens": self.cache_creation_input_tokens,
        }


# --- provider event stream -------------------------------------------------


@dataclass(slots=True)
class TextDelta:
    text: str


@dataclass(slots=True)
class ThinkingDelta:
    text: str


@dataclass(slots=True)
class ThinkingSignature:
    signature: str


@dataclass(slots=True)
class ToolUse:
    call: ToolCall


@dataclass(slots=True)
class UsageEvent:
    usage: Usage


@dataclass(slots=True)
class StopEvent:
    stop_reason: str


ModelEvent = (
    TextDelta | ThinkingDelta | ThinkingSignature | ToolUse | UsageEvent | StopEvent
)


@dataclass(slots=True)
class ModelRequest:
    model: str
    system: str
    messages: list[Message]
    tools: list[dict[str, Any]] = field(default_factory=list)
    max_tokens: int = 64000
    thinking: bool = True
    effort: str | None = "high"
    cache: bool = True
