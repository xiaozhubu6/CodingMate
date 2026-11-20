"""Disk-backed completion cache.

Keyed by the full request (model, system, messages, tools, params). Opt-in:
a cached completion for identical input is replayed without a network call, so
stale file state can be returned until the TTL expires.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from codingagent.models import (
    ModelEvent,
    ModelRequest,
    StopEvent,
    TextDelta,
    ThinkingDelta,
    ThinkingSignature,
    ToolCall,
    ToolUse,
    Usage,
    UsageEvent,
)

CACHE_DIR = Path.home() / ".codingagent" / "cache"
DEFAULT_TTL = 3600


def _event_to_dict(event: ModelEvent) -> dict[str, Any]:
    if isinstance(event, TextDelta):
        return {"t": "text", "v": event.text}
    if isinstance(event, ThinkingDelta):
        return {"t": "thinking", "v": event.text}
    if isinstance(event, ThinkingSignature):
        return {"t": "signature", "v": event.signature}
    if isinstance(event, ToolUse):
        return {
            "t": "tool",
            "id": event.call.id,
            "name": event.call.name,
            "args": event.call.arguments,
        }
    if isinstance(event, UsageEvent):
        return {"t": "usage", "v": event.usage.as_dict()}
    if isinstance(event, StopEvent):
        return {"t": "stop", "v": event.stop_reason}
    return {"t": "unknown"}


def _event_from_dict(data: dict[str, Any]) -> ModelEvent | None:
    kind = data.get("t")
    if kind == "text":
        return TextDelta(str(data.get("v", "")))
    if kind == "thinking":
        return ThinkingDelta(str(data.get("v", "")))
    if kind == "signature":
        return ThinkingSignature(str(data.get("v", "")))
    if kind == "tool":
        return ToolUse(
            ToolCall(
                id=str(data.get("id", "")),
                name=str(data.get("name", "")),
                arguments=data.get("args") or {},
            )
        )
    if kind == "usage":
        raw = data.get("v") or {}
        return UsageEvent(Usage(**{k: int(raw.get(k, 0)) for k in Usage.__annotations__}))
    if kind == "stop":
        return StopEvent(str(data.get("v", "end_turn")))
    return None


class PromptCache:
    def __init__(self, enabled: bool = False, directory: Path | None = None, ttl: int = DEFAULT_TTL):
        self.enabled = enabled
        self.directory = directory or CACHE_DIR
        self.ttl = ttl

    def key(self, request: ModelRequest) -> str:
        payload = {
            "model": request.model,
            "system": request.system,
            "tools": request.tools,
            "max_tokens": request.max_tokens,
            "thinking": request.thinking,
            "effort": request.effort,
            "messages": [
                {
                    "role": message.role,
                    "blocks": [
                        {
                            "type": block.type,
                            "text": block.text,
                            "thinking": block.thinking,
                            "signature": block.signature,
                            "id": block.id,
                            "name": block.name,
                            "input": block.input,
                            "content": block.content,
                            "is_error": block.is_error,
                        }
                        for block in message.blocks
                    ],
                }
                for message in request.messages
            ],
        }
        encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def get(self, key: str) -> list[ModelEvent] | None:
        if not self.enabled:
            return None
        path = self._path(key)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if time.time() - float(data.get("created_at", 0)) > self.ttl:
            path.unlink(missing_ok=True)
            return None
        events = [_event_from_dict(item) for item in data.get("events") or []]
        return [event for event in events if event is not None]

    def put(self, key: str, events: list[ModelEvent]) -> None:
        if not self.enabled or not events:
            return
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            payload = {
                "created_at": time.time(),
                "events": [_event_to_dict(event) for event in events],
            }
            self._path(key).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            # Cache failures must never break a turn.
            self.enabled = False
