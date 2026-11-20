"""Context management: trimming old tool output, then model-summarised compaction."""

from __future__ import annotations

from codingagent.engine.session import Session
from codingagent.models import (
    Block,
    Message,
    ModelRequest,
    StopEvent,
    TextDelta,
    Usage,
    UsageEvent,
)
from codingagent.providers.base import Provider, ProviderError

KEEP_RECENT = 8
PLACEHOLDER = "[较早的工具输出已裁剪]"

SUMMARY_SYSTEM = """你是上下文压缩器。把给定的对话历史压缩成一份可直接替代原文的摘要。

保留：用户目标、已经完成的修改、关键文件路径、重要命令与结果、尚未解决的问题、用户的偏好和约束。
不要编造、不要添加原文没有的信息；工具输出只保留结论和关键数据。
用中文输出，控制在 800 字以内。"""


def estimate_tokens(session: Session) -> int:
    """Rough character/4 estimate; good enough for a threshold."""
    chars = 0
    for message in session.messages:
        for block in message.blocks:
            chars += len(block.text) + len(block.thinking) + len(block.content)
            chars += len(str(block.input))
    return chars // 4


def trim_old_tool_results(session: Session, keep_recent: int = KEEP_RECENT) -> int:
    """Replace all but the most recent tool outputs. Returns messages changed."""
    indexes = [
        index
        for index, message in enumerate(session.messages)
        for block in message.blocks
        if block.type == "tool_result" and len(block.content) > len(PLACEHOLDER)
    ]
    stale = indexes[:-keep_recent] if keep_recent else indexes
    changed = 0
    for index in stale:
        message = session.messages[index]
        message.blocks = [
            Block(type="tool_result", id=b.id, content=PLACEHOLDER, is_error=b.is_error)
            if b.type == "tool_result"
            else b
            for b in message.blocks
        ]
        changed += 1
    return changed


def find_split(messages: list[Message], keep_recent: int) -> int:
    """Index where the kept tail starts.

    The split must land on a user message that starts a new turn (has text,
    not only tool results), otherwise the tail would begin with a tool_result
    whose tool_use was summarised away.
    """
    if len(messages) <= keep_recent + 1:
        return 0
    split = max(0, len(messages) - keep_recent)
    while split < len(messages) - 1:
        message = messages[split]
        if message.role == "user" and any(
            block.type == "text" and block.text for block in message.blocks
        ):
            return split
        split += 1
    return 0


def compact_with_model(
    provider: Provider,
    session: Session,
    *,
    model: str,
    max_tokens: int = 8000,
    keep_recent: int = KEEP_RECENT,
) -> bool:
    split = find_split(session.messages, keep_recent)
    if split <= 0:
        return False

    older = session.messages[:split]
    recent = session.messages[split:]
    request = ModelRequest(
        model=model,
        system=SUMMARY_SYSTEM,
        messages=older + [Message.user_text("请压缩以上对话。")],
        tools=[],
        max_tokens=max_tokens,
        thinking=False,
        effort="low",
        cache=False,
    )

    parts: list[str] = []
    usage = Usage()
    try:
        for event in provider.stream(request):
            if isinstance(event, TextDelta):
                parts.append(event.text)
            elif isinstance(event, UsageEvent):
                usage.add(event.usage)
            elif isinstance(event, StopEvent):
                break
    except ProviderError:
        return False

    summary = "".join(parts).strip()
    if not summary:
        return False

    session.messages = [
        Message.user_text(f"[上下文压缩摘要]\n{summary}")
    ] + recent
    session.usage.add(usage)
    return True
