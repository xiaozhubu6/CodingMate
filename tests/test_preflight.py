from __future__ import annotations

from codingagent.providers.preflight import (
    DEFAULT_CONTEXT_WINDOW,
    context_window,
    estimate_request_tokens,
    preflight,
)
from codingagent.models import Message


def test_known_model_window() -> None:
    assert context_window("claude-opus-5-5") == 1_000_000
    assert context_window("claude-haiku-4-5") == 200_000


def test_unknown_model_gets_default() -> None:
    assert context_window("some-local-model") == DEFAULT_CONTEXT_WINDOW


def test_estimate_grows_with_messages() -> None:
    one = estimate_request_tokens("sys", [Message.user_text("hi")], [])
    two = estimate_request_tokens("sys", [Message.user_text("hi" * 1000)], [])
    assert two > one


def test_small_request_passes() -> None:
    assert (
        preflight(
            model="claude-opus-5-5",
            system="system",
            messages=[Message.user_text("hello")],
            tools=[],
            max_tokens=8000,
        )
        is None
    )


def test_oversized_request_is_reported() -> None:
    problem = preflight(
        model="some-local-model",
        system="system",
        messages=[Message.user_text("x" * 2_000_000)],
        tools=[],
        max_tokens=8000,
    )
    assert problem is not None
    assert "上下文超限" in problem


def test_max_tokens_at_window_is_reported() -> None:
    problem = preflight(
        model="claude-haiku-4-5",
        system="",
        messages=[Message.user_text("hi")],
        tools=[],
        max_tokens=200_000,
    )
    assert problem is not None


def test_engine_stops_on_context_limit(tmp_path) -> None:
    from typing import Iterator

    from codingagent.engine.loop import Engine
    from codingagent.engine.session import Session
    from codingagent.models import ModelEvent, ModelRequest, StopEvent, TextDelta
    from codingagent.security.policy import FULL_ACCESS, Policy
    from codingagent.tools.registry import ToolRegistry

    class Provider:
        name = "p"
        called = 0

        def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
            Provider.called += 1
            yield TextDelta("should not run")
            yield StopEvent("end_turn")

    engine = Engine(Provider(), ToolRegistry([]), Policy(mode=FULL_ACCESS))
    session = Session.new(tmp_path)
    session.messages = [Message.user_text("x" * 2_000_000)]

    summary = engine.run_turn(session, "go", model="some-local-model")

    assert summary.stop_reason == "context_limit"
    assert Provider.called == 0
