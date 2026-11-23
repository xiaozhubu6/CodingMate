"""OpenAI-compatible provider: one client for every OpenAI-protocol gateway.

Works with OpenAI itself, DashScope, xAI, Ollama, vLLM and any self-hosted
gateway: the caller supplies base_url, model and api_key.
"""

from __future__ import annotations

import base64
import json
import time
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

DEFAULT_BASE_URL = "https://api.openai.com/v1"


def to_wire_messages(messages: list[Message]) -> list[dict[str, Any]]:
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
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 600.0,
        max_retries: int = 3,
    ):
        self.name = "openai"
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = api_key
        self.client = httpx.Client(timeout=timeout)
        self.max_retries = max_retries
        self._stream_cm: Any = None  # held so GC cannot close the active stream

    def _open_stream(
        self, url: str, payload: dict[str, Any], headers: dict[str, str]
    ) -> httpx.Response:
        """Open the SSE connection with retry/backoff.

        Only the connection phase retries: once events start flowing the
        generator owns the stream, so a mid-stream failure surfaces directly
        instead of replaying a partial answer.
        """
        attempt = 0
        while True:
            try:
                cm = self.client.stream(
                    "POST", url, json=payload, headers=headers
                )
                response = cm.__enter__()
                # A detached __enter__() lets the temporary context manager
                # get GC'd, which closes the stream mid-read (StreamClosed).
                # Hold it on the instance for the lifetime of this response.
                self._stream_cm = cm
            except httpx.HTTPError as exc:
                if attempt >= self.max_retries:
                    raise ProviderError(
                        f"无法连接（{url}）：{exc}", retryable=True
                    ) from exc
            else:
                if response.status_code < 400:
                    return response
                body = response.read().decode("utf-8", "replace")[:2000]
                retryable = response.status_code == 429 or response.status_code >= 500
                response.close()
                if not retryable or attempt >= self.max_retries:
                    raise ProviderError(
                        f"返回 {response.status_code}：{body}", retryable=retryable
                    )
            delay = min(0.5 * (2**attempt), 8.0)
            time.sleep(delay)
            attempt += 1

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": to_wire_messages(request.messages),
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
        payload["stream_options"] = {"include_usage": True}

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        url = urljoin(self.base_url + "/", "chat/completions")
        response = self._open_stream(url, payload, headers)
        try:
            yield from self._convert(response)
        except (httpx.HTTPError, httpx.StreamError) as exc:
            # StreamError subclasses RuntimeError (not HTTPError) in some
            # httpx versions; mid-stream disconnects must still look like
            # other provider failures so the engine can retry/fallback.
            raise ProviderError(
                f"流式连接中断：{exc}", retryable=True
            ) from exc
        finally:
            cm, self._stream_cm = self._stream_cm, None
            if cm is not None:
                cm.__exit__(None, None, None)
            else:
                response.close()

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
