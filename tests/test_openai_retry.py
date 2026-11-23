from __future__ import annotations

from typing import Any

import httpx
import pytest

from codingagent.models import ModelRequest, Message
from codingagent.providers.base import ProviderError
from codingagent.providers.openai_compat import OpenAiCompatProvider


class FakeStream:
    def __init__(self, response: Any | Exception):
        self._response = response

    def __enter__(self) -> Any:
        if isinstance(self._response, Exception):
            raise self._response
        return self._response

    def __exit__(self, *args: Any) -> None:
        if not isinstance(self._response, Exception):
            self._response.close()


class FakeResponse:
    def __init__(self, status: int = 200, lines: list[str] | None = None):
        self.status_code = status
        self._lines = lines or [
            'data: {"choices":[{"delta":{"content":"hi"}}]}',
            'data: {"usage":{"prompt_tokens":1,"completion_tokens":1}}',
            "data: [DONE]",
        ]
        self.closed = False

    def read(self) -> bytes:
        return b"error body"

    def close(self) -> None:
        self.closed = True

    def iter_lines(self) -> list[str]:
        return self._lines


def _request() -> ModelRequest:
    return ModelRequest(
        model="gpt-test",
        system="",
        messages=[Message.user_text("hello")],
        max_tokens=100,
        thinking=False,
    )


def _provider(monkeypatch: pytest.MonkeyPatch, responses: list[Any], retries: int = 3):
    provider = OpenAiCompatProvider(
        api_key="k", base_url="http://localhost:9/v1", max_retries=retries
    )
    monkeypatch.setattr(provider.client, "stream", lambda *a, **k: FakeStream(responses.pop(0)))
    monkeypatch.setattr("codingagent.providers.openai_compat.time.sleep", lambda *_: None)
    return provider, responses


def test_retries_connect_errors_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    ok = FakeResponse()
    provider, responses = _provider(
        monkeypatch,
        [httpx.ConnectError("down"), httpx.ConnectError("down"), ok],
    )

    events = list(provider.stream(_request()))
    text = [event for event in events if event.__class__.__name__ == "TextDelta"]

    assert text and text[0].text == "hi"
    assert responses == []  # both failures were consumed before success


def test_retries_5xx_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, _ = _provider(
        monkeypatch, [FakeResponse(status=503), FakeResponse(status=200)]
    )

    events = list(provider.stream(_request()))
    assert any(event.__class__.__name__ == "StopEvent" for event in events)


def test_gives_up_after_max_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, _ = _provider(
        monkeypatch,
        [FakeResponse(status=500) for _ in range(4)],
        retries=3,
    )

    with pytest.raises(ProviderError) as exc:
        list(provider.stream(_request()))
    assert exc.value.retryable is True


def test_4xx_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[FakeResponse] = []

    def stream(*args: Any, **kwargs: Any) -> FakeStream:
        response = FakeResponse(status=400)
        calls.append(response)
        return FakeStream(response)

    provider = OpenAiCompatProvider(
        api_key="k", base_url="http://localhost:9/v1", max_retries=3
    )
    monkeypatch.setattr(provider.client, "stream", stream)
    monkeypatch.setattr("codingagent.providers.openai_compat.time.sleep", lambda *_: None)

    with pytest.raises(ProviderError) as exc:
        list(provider.stream(_request()))
    assert exc.value.retryable is False
    assert len(calls) == 1
