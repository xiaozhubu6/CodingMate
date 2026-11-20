"""Anthropic Messages API provider (official SDK)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Iterator

import anthropic

from codingagent.models import (
    Block,
    Message,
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
from codingagent.providers.base import ProviderError


def to_wire_messages(messages: list[Message]) -> list[dict[str, Any]]:
    wire: list[dict[str, Any]] = []
    for message in messages:
        blocks: list[dict[str, Any]] = []
        for block in message.blocks:
            if block.type == "text":
                if block.text:
                    blocks.append({"type": "text", "text": block.text})
            elif block.type == "thinking":
                entry: dict[str, Any] = {"type": "thinking", "thinking": block.thinking}
                if block.signature:
                    entry["signature"] = block.signature
                blocks.append(entry)
            elif block.type == "tool_use":
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    }
                )
            elif block.type == "tool_result":
                blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": block.content,
                        "is_error": block.is_error,
                    }
                )
            elif block.type in ("image", "document"):
                converted = _media_block(block)
                if converted is not None:
                    blocks.append(converted)
                else:
                    blocks.append(
                        {"type": "text", "text": f"[附件不可用：{block.media_path}]"}
                    )
        if blocks:
            wire.append({"role": message.role, "content": blocks})
    return wire


def _media_block(block: Any) -> dict[str, Any] | None:
    try:
        data = Path(block.media_path).read_bytes()
    except OSError:
        return None
    encoded = base64.standard_b64encode(data).decode("ascii")
    if block.type == "image":
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": block.media_type or "image/png",
                "data": encoded,
            },
        }
    return {
        "type": "document",
        "source": {
            "type": "base64",
            "media_type": block.media_type or "application/pdf",
            "data": encoded,
        },
    }


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        api_key: str | None = None,
        auth_token: str | None = None,
        base_url: str | None = None,
        timeout: float = 600.0,
    ):
        kwargs: dict[str, Any] = {"timeout": timeout, "max_retries": 2}
        if api_key:
            kwargs["api_key"] = api_key
        elif auth_token:
            # Bearer token (OAuth / proxy). The SDK sends it as Authorization.
            kwargs["auth_token"] = auth_token
        if base_url:
            kwargs["base_url"] = base_url
        self.client = anthropic.Anthropic(**kwargs)

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        kwargs: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "messages": to_wire_messages(request.messages),
        }
        if request.system:
            kwargs["system"] = request.system
        if request.tools:
            kwargs["tools"] = request.tools
        if request.thinking:
            kwargs["thinking"] = {"type": "adaptive", "display": "summarized"}
        if request.effort:
            kwargs["output_config"] = {"effort": request.effort}
        if request.cache:
            kwargs["cache_control"] = {"type": "ephemeral"}

        try:
            with self.client.messages.stream(**kwargs) as stream:
                yield from _convert_stream(stream)
        except anthropic.AuthenticationError as exc:
            raise ProviderError(f"Anthropic 鉴权失败：{exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError(f"Anthropic 限流：{exc.message}", retryable=True) from exc
        except anthropic.BadRequestError as exc:
            raise ProviderError(f"请求被拒绝：{exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(f"无法连接 Anthropic：{exc}", retryable=True) from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(
                f"Anthropic 返回 {exc.status_code}：{exc.message}",
                retryable=exc.status_code >= 500,
            ) from exc


def _convert_stream(stream: Any) -> Iterator[ModelEvent]:
    usage = Usage()
    pending: dict[int, dict[str, Any]] = {}
    stop_reason = "end_turn"

    for event in stream:
        kind = event.type
        if kind == "message_start":
            message_usage = event.message.usage
            usage.input_tokens += getattr(message_usage, "input_tokens", 0) or 0
            usage.cache_read_input_tokens += (
                getattr(message_usage, "cache_read_input_tokens", 0) or 0
            )
            usage.cache_creation_input_tokens += (
                getattr(message_usage, "cache_creation_input_tokens", 0) or 0
            )
        elif kind == "content_block_start":
            block = event.content_block
            if block.type == "tool_use":
                pending[event.index] = {
                    "id": block.id,
                    "name": block.name,
                    "json": "",
                }
            elif block.type == "thinking":
                pending[event.index] = {
                    "thinking": getattr(block, "thinking", "") or "",
                    "signature": getattr(block, "signature", None),
                }
        elif kind == "content_block_delta":
            delta = event.delta
            if delta.type == "text_delta":
                yield TextDelta(delta.text)
            elif delta.type == "thinking_delta":
                pending.setdefault(event.index, {"thinking": "", "signature": None})
                pending[event.index]["thinking"] += delta.thinking
                yield ThinkingDelta(delta.thinking)
            elif delta.type == "signature_delta":
                pending.setdefault(event.index, {"thinking": "", "signature": None})
                pending[event.index]["signature"] = delta.signature
                yield ThinkingSignature(delta.signature)
            elif delta.type == "input_json_delta":
                pending.setdefault(event.index, {"id": "", "name": "", "json": ""})
                pending[event.index]["json"] += delta.partial_json
        elif kind == "content_block_stop":
            entry = pending.pop(event.index, None)
            if entry and entry.get("name"):
                try:
                    arguments = json.loads(entry["json"] or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                yield ToolUse(
                    ToolCall(
                        id=entry.get("id", ""),
                        name=entry["name"],
                        arguments=arguments if isinstance(arguments, dict) else {},
                    )
                )
        elif kind == "message_delta":
            if getattr(event, "usage", None):
                usage.output_tokens += getattr(event.usage, "output_tokens", 0) or 0
            if getattr(event.delta, "stop_reason", None):
                stop_reason = event.delta.stop_reason

    yield UsageEvent(usage)
    yield StopEvent(stop_reason)


def build_tool_specs(tools: list[Any]) -> list[dict[str, Any]]:
    """Convert registered tools to Anthropic tool definitions."""
    specs = []
    for tool in tools:
        specs.append(
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
                "strict": True,
                "eager_input_streaming": True,
            }
        )
    return specs
