from __future__ import annotations

from pathlib import Path
from typing import Iterator

from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import ModelEvent, ModelRequest, StopEvent, TextDelta
from codingagent.providers.base import ProviderError
from codingagent.providers.cache import PromptCache
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.registry import ToolRegistry


class CountingProvider:
    name = "counting"

    def __init__(self) -> None:
        self.calls = 0

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        self.calls += 1
        yield TextDelta("answer")
        yield StopEvent("end_turn")


def engine_with(provider, tmp_path: Path, **kwargs) -> Engine:
    return Engine(provider, ToolRegistry([]), Policy(mode=FULL_ACCESS), **kwargs)


def test_cache_replays_identical_request(tmp_path: Path) -> None:
    provider = CountingProvider()
    cache = PromptCache(enabled=True, directory=tmp_path / "cache")
    engine = engine_with(provider, tmp_path, cache=cache)

    first = Session.new(tmp_path)
    engine.run_turn(first, "hi", model="test-model")
    second = Session.new(tmp_path)
    engine.run_turn(second, "hi", model="test-model")

    assert provider.calls == 1
    assert first.messages[-1].text() == "answer"
    assert second.messages[-1].text() == "answer"


def test_cache_disabled_calls_provider_twice(tmp_path: Path) -> None:
    provider = CountingProvider()
    cache = PromptCache(enabled=False, directory=tmp_path / "cache")
    engine = engine_with(provider, tmp_path, cache=cache)

    engine.run_turn(Session.new(tmp_path), "hi", model="test-model")
    engine.run_turn(Session.new(tmp_path), "hi", model="test-model")

    assert provider.calls == 2


def test_cache_key_changes_with_messages(tmp_path: Path) -> None:
    provider = CountingProvider()
    cache = PromptCache(enabled=True, directory=tmp_path / "cache")
    engine = engine_with(provider, tmp_path, cache=cache)

    engine.run_turn(Session.new(tmp_path), "hi", model="test-model")
    engine.run_turn(Session.new(tmp_path), "different", model="test-model")

    assert provider.calls == 2


class RoutingProvider:
    name = "routing"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        if request.model == "bad":
            raise ProviderError("bad model", retryable=True)
        yield TextDelta(f"from {request.model}")
        yield StopEvent("end_turn")


class NoticeSink:
    def __init__(self) -> None:
        self.notices: list[str] = []

    def text(self, text: str) -> None: ...
    def thinking(self, text: str) -> None: ...
    def tool_start(self, call) -> None: ...
    def tool_result(self, call, output, is_error) -> None: ...
    def usage(self, usage) -> None: ...
    def notice(self, text: str) -> None:
        self.notices.append(text)

    def turn_end(self, summary) -> None: ...


def test_fallback_model_is_used_after_failure(tmp_path: Path) -> None:
    engine = engine_with(RoutingProvider(), tmp_path, fallbacks=["good"])
    session = Session.new(tmp_path)
    sink = NoticeSink()

    summary = engine.run_turn(session, "go", model="bad", sink=sink)

    assert summary.stop_reason == "end_turn"
    assert session.messages[-1].text() == "from good"
    assert any("尝试 good" in notice for notice in sink.notices)


def test_all_models_failing_reports_error(tmp_path: Path) -> None:
    class AlwaysFails:
        name = "fail"

        def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
            raise ProviderError("nope")
            yield  # pragma: no cover

    engine = engine_with(AlwaysFails(), tmp_path, fallbacks=["also-bad"])
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "go", model="bad")

    assert summary.stop_reason == "error"
    assert [message.role for message in session.messages] == ["user"]
