from __future__ import annotations

import httpx
import pytest

from codingagent.models import Block, Message, ModelRequest, TextDelta
from codingagent.providers.base import ProviderError
from codingagent.providers.openai_compat import (
    OpenAiCompatProvider,
    to_wire_messages,
)


def sample_messages() -> list[Message]:
    return [
        Message.user_text("please read a.py"),
        Message(
            role="assistant",
            blocks=[
                Block(type="thinking", thinking="I should read", signature="sig"),
                Block(type="text", text="reading"),
                Block(type="tool_use", id="c1", name="Read", input={"path": "a.py"}),
            ],
        ),
        Message.tool_results([Block.tool_result_block("c1", "file body")]),
    ]


def test_openai_wire_shape() -> None:
    wire = to_wire_messages(sample_messages())

    assistant = wire[1]
    assert assistant["role"] == "assistant"
    assert assistant["content"] == "reading"
    assert assistant["reasoning_content"] == "I should read"
    assert assistant["tool_calls"][0]["function"]["name"] == "Read"
    assert assistant["tool_calls"][0]["function"]["arguments"] == '{"path": "a.py"}'

    tool_message = wire[2]
    assert tool_message == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": "file body",
    }


def test_provider_uses_supplied_base_url_and_key() -> None:
    provider = OpenAiCompatProvider(
        api_key="k", base_url="https://gw.example.com/v1"
    )
    assert provider.base_url == "https://gw.example.com/v1"
    assert provider.api_key == "k"


def test_openai_mid_stream_disconnect_becomes_provider_error() -> None:
    """A closed stream during iteration must not leak a raw httpx error."""
    provider = OpenAiCompatProvider(api_key="k")

    class BrokenResponse:
        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"partial"}}]}'
            raise httpx.StreamClosed()

        def close(self) -> None:
            pass

    provider._open_stream = lambda *a, **kw: BrokenResponse()
    request = ModelRequest(
        model="gpt-x",
        system="",
        messages=[Message.user_text("hi")],
    )
    with pytest.raises(ProviderError) as exc_info:
        list(provider.stream(request))
    assert exc_info.value.retryable is True
    assert "中断" in str(exc_info.value)


def test_stream_context_manager_is_held_until_iteration_ends() -> None:
    """A detached __enter__() lets GC close the live stream; the provider
    must retain the context manager on the instance and exit it afterwards."""

    class FakeResponse:
        def __init__(self) -> None:
            self.status_code = 200
            self.closed = False
            self._lines = iter(
                ['data: {"choices":[{"delta":{"content":"ok"}}]}', "data: [DONE]"]
            )

        def iter_lines(self):
            yield from self._lines

        def close(self) -> None:
            self.closed = True

    class FakeCM:
        def __init__(self, response: FakeResponse) -> None:
            self.response = response
            self.exited = False

        def __enter__(self) -> FakeResponse:
            return self.response

        def __exit__(self, *exc: object) -> None:
            self.exited = True

    class FakeClient:
        def __init__(self, cm: FakeCM) -> None:
            self.cm = cm

        def stream(self, *args: object, **kwargs: object) -> FakeCM:
            return self.cm

    provider = OpenAiCompatProvider(api_key="k")
    cm = FakeCM(FakeResponse())
    provider.client = FakeClient(cm)

    request = ModelRequest(
        model="gpt-x",
        system="",
        messages=[Message.user_text("hi")],
    )
    events = list(provider.stream(request))
    assert any(isinstance(e, TextDelta) and e.text == "ok" for e in events)
    assert cm.exited is True  # context manager exited in finally
    assert provider._stream_cm is None


def test_build_provider_passes_timeout_and_retries() -> None:
    from codingagent.providers.registry import build_provider

    # 默认长任务保持宽松策略。
    default = build_provider(api_key="k", base_url="https://x")
    assert default.max_retries == 3
    assert default.client.timeout.connect == 600.0

    # 连通性测试用短超时、零重试实现快速失败。
    probe = build_provider(api_key="k", base_url="https://x", timeout=15.0, max_retries=0)
    assert probe.max_retries == 0
    assert probe.client.timeout.connect == 15.0
