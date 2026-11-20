"""OpenAI-compatible provider: DeepSeek, Ollama, gateways, and OpenAI itself."""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urljoin

import httpx

from codingagent.models import (
    Message,
    ModelEvent,
    ModelRequest,
    StopEvent,
    TextDelta,
    ThinkingDelta,
    ToolCall,
    ToolUse,
    Usage,
    UsageEvent,
)
from codingagent.providers.base import ProviderError


@dataclass(frozen=True)
class CompatProfile:
    name: str
    base_url_env: str
    default_base_url: str
    api_key_env: str = ""
    reasoning_content: bool = False
    supports_usage_stream: bool = True


PROFILES: dict[str, CompatProfile] = {
    "openai": CompatProfile(
        "openai", "OPENAI_BASE_URL", "https://api.openai.com/v1", "OPENAI_API_KEY"
    ),
    "dashscope": CompatProfile(
        "dashscope",
        "DASHSCOPE_BASE_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "DASHSCOPE_API_KEY",
        reasoning_content=True,
    ),
    "ollama": CompatProfile(
        "ollama", "OLLAMA_HOST", "http://localhost:11434/v1", reasoning_content=True
    ),
    "custom": CompatProfile(
        "custom", "OPENAI_BASE_URL", "http://localhost:8000/v1", "OPENAI_API_KEY"
    ),
    "xai": CompatProfile("xai", "XAI_BASE_URL", "https://api.x.ai/v1", "XAI_API_KEY"),
}


def to_wire_messages(
    messages: list[Message], *, reasoning_content: bool
) -> list[dict[str, Any]]:
    wire: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "assistant":
            text = "".join(b.text for b in message.blocks if b.type == "text")
            tool_calls = [
                {
                    "id": b.id,
                    "type": "function",
                    "function": {
                        "name": b.name,
                        "arguments": json.dumps(b.input, ensure_ascii=False),
                    },
                }
                for b in message.blocks
                if b.type == "tool_use"
            ]
            entry: dict[str, Any] = {"role": "assistant", "content": text or None}
            if tool_calls:
                entry["tool_calls"] = tool_calls
            if reasoning_content:
                thinking = "".join(
                    b.thinking for b in message.blocks if b.type == "thinking"
                )
                if thinking:
                    entry["reasoning_content"] = thinking
            wire.append(entry)
        else:
            text = "".join(b.text for b in message.blocks if b.type == "text")
            images = [b for b in message.blocks if b.type == "image"]
            documents = [b for b in message.blocks if b.type == "document"]
            if documents:
                text += f"\n[不支持 PDF 附件 {len(documents)} 个]"
            if images:
                content: list[dict[str, Any]] = []
                if text:
                    content.append({"type": "text", "text": text})
                for image in images:
                    try:
                        data = Path(image.media_path).read_bytes()
                    except OSError:
                        content.append(
                            {"type": "text", "text": f"[附件不可用：{image.media_path}]"}
                        )
                        continue
                    encoded = base64.standard_b64encode(data).decode("ascii")
                    mime = image.media_type or "image/png"
                    content.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{encoded}"},
                        }
                    )
                wire.append({"role": "user", "content": content})
            elif text:
                wire.append({"role": "user", "content": text})
            for block in message.blocks:
                if block.type == "tool_result":
                    wire.append(
                        {
                            "role": "tool",
                            "tool_call_id": block.id,
                            "content": block.content,
                        }
                    )
    return wire


class OpenAiCompatProvider:
    def __init__(
        self,
        profile: CompatProfile,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 600.0,
    ):
        self.profile = profile
        self.name = profile.name
        self.base_url = (
            base_url
            or os.environ.get(profile.base_url_env)
            or profile.default_base_url
        ).rstrip("/")
        self.api_key = api_key or (
            os.environ.get(profile.api_key_env) if profile.api_key_env else None
        )
        self.client = httpx.Client(timeout=timeout)

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": to_wire_messages(
                request.messages, reasoning_content=self.profile.reasoning_content
            ),
            "stream": True,
            "max_tokens": request.max_tokens,
        }
        if request.system:
            payload["messages"].insert(0, {"role": "system", "content": request.system})
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool["description"],
                        "parameters": tool["input_schema"],
                    },
                }
                for tool in request.tools
            ]
            payload["tool_choice"] = "auto"
        if self.profile.supports_usage_stream:
            payload["stream_options"] = {"include_usage": True}

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        url = urljoin(self.base_url + "/", "chat/completions")
        try:
            with self.client.stream(
                "POST", url, json=payload, headers=headers
            ) as response:
                if response.status_code >= 400:
                    body = response.read().decode("utf-8", "replace")[:2000]
                    raise ProviderError(
                        f"{self.profile.name} 返回 {response.status_code}：{body}",
                        retryable=response.status_code in (429,) or response.status_code >= 500,
                    )
                yield from self._convert(response)
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"无法连接 {self.profile.name}（{url}）：{exc}", retryable=True
            ) from exc

    def _convert(self, response: httpx.Response) -> Iterator[ModelEvent]:
        usage = Usage()
        pending: dict[int, dict[str, Any]] = {}
        stop_reason = "end_turn"

        for line in response.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue

            if chunk.get("usage"):
                raw = chunk["usage"]
                usage.input_tokens += raw.get("prompt_tokens", 0) or 0
                usage.output_tokens += raw.get("completion_tokens", 0) or 0
                details = raw.get("prompt_tokens_details") or {}
                usage.cache_read_input_tokens += details.get("cached_tokens", 0) or 0

            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    yield TextDelta(delta["content"])
                if delta.get("reasoning_content"):
                    yield ThinkingDelta(delta["reasoning_content"])
                for entry in delta.get("tool_calls") or []:
                    index = entry.get("index", 0)
                    slot = pending.setdefault(
                        index, {"id": "", "name": "", "arguments": ""}
                    )
                    if entry.get("id"):
                        slot["id"] = entry["id"]
                    function = entry.get("function") or {}
                    if function.get("name"):
                        slot["name"] = function["name"]
                    if function.get("arguments"):
                        slot["arguments"] += function["arguments"]
                if choice.get("finish_reason"):
                    stop_reason = choice["finish_reason"]

        for _, slot in sorted(pending.items()):
            if not slot["name"]:
                continue
            try:
                arguments = json.loads(slot["arguments"] or "{}")
            except json.JSONDecodeError:
                arguments = {}
            yield ToolUse(
                ToolCall(
                    id=slot["id"] or f"call_{_}",
                    name=slot["name"],
                    arguments=arguments if isinstance(arguments, dict) else {},
                )
            )

        yield UsageEvent(usage)
        yield StopEvent(stop_reason)
