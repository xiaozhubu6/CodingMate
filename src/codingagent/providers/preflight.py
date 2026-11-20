"""Reject requests that cannot fit before spending a round trip on them."""

from __future__ import annotations

import json

from codingagent.models import Message

# Known context windows. Unknown models get a conservative default.
CONTEXT_WINDOWS: dict[str, int] = {
    "claude-opus-5-5": 1_000_000,
    "claude-opus-5": 1_000_000,
    "claude-opus-4-8": 1_000_000,
    "claude-opus-4-7": 1_000_000,
    "claude-opus-4-6": 1_000_000,
    "claude-sonnet-5-5": 1_000_000,
    "claude-sonnet-5": 1_000_000,
    "claude-sonnet-4-6": 1_000_000,
    "claude-haiku-5-5": 1_000_000,
    "claude-haiku-4-5": 200_000,
    "claude-fable-5-2": 1_000_000,
    "claude-fable-5-1": 1_000_000,
    "claude-fable-5": 1_000_000,
}

DEFAULT_CONTEXT_WINDOW = 200_000


def context_window(model: str) -> int:
    return CONTEXT_WINDOWS.get(model, DEFAULT_CONTEXT_WINDOW)


def estimate_request_tokens(
    system: str, messages: list[Message], tools: list[dict]
) -> int:
    chars = len(system)
    for message in messages:
        for block in message.blocks:
            chars += len(block.text) + len(block.thinking) + len(block.content)
            chars += len(json.dumps(block.input, ensure_ascii=False))
        chars += 8  # per-message overhead
    if tools:
        chars += len(json.dumps(tools, ensure_ascii=False))
    return chars // 4


def preflight(
    *,
    model: str,
    system: str,
    messages: list[Message],
    tools: list[dict],
    max_tokens: int,
) -> str | None:
    """Return a human-readable problem, or None when the request fits."""
    estimated = estimate_request_tokens(system, messages, tools)
    window = context_window(model)
    available = window - max_tokens
    if available <= 0:
        return f"max_tokens（{max_tokens}）不小于模型上下文窗口（{window}）"
    if estimated > available:
        return (
            f"上下文超限：约 {estimated} tokens，可用 {available} "
            f"（窗口 {window}，预留输出 {max_tokens}）"
        )
    return None
