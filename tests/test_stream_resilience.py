from __future__ import annotations

import time
from pathlib import Path
from typing import Iterator

from codingagent.engine.events import NullSink
from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import ModelEvent, ModelRequest, StopEvent, TextDelta, Usage, UsageEvent
from codingagent.providers.base import ProviderError
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.base import BaseTool, ToolResult
from codingagent.tools.registry import ToolRegistry


class NoticeSink(NullSink):
    def __init__(self) -> None:
        self.notices: list[str] = []

    def notice(self, text: str) -> None:
        self.notices.append(text)


class EmptyTool(BaseTool):
    name = "Echo"
    read_only = True

    def execute(self, args, ctx):
        return ToolResult("ok")


def make_engine(provider) -> Engine:
    return Engine(provider, ToolRegistry([EmptyTool()]), Policy(mode=FULL_ACCESS))


class SlowProvider:
    name = "slow"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        time.sleep(0.5)
        yield TextDelta("late")
        yield UsageEvent(Usage())
        yield StopEvent("end_turn")


def test_stall_emits_nudge_then_completes(tmp_path: Path) -> None:
    engine = make_engine(SlowProvider())
    engine.stall_timeout = 0.2
    sink = NoticeSink()

    summary = engine.run_turn(Session.new(tmp_path), "hi", sink=sink)

    assert summary.stop_reason == "end_turn"
    assert any("没有响应" in text for text in sink.notices)


class FlakyProvider:
    name = "flaky"

    def __init__(self, failures: int, retryable: bool = True):
        self.failures = failures
        self.retryable = retryable
        self.calls = 0

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        self.calls += 1
        if self.calls <= self.failures:
            raise ProviderError("transient", retryable=self.retryable)
        yield TextDelta("recovered")
        yield StopEvent("end_turn")


def test_retryable_failure_retries_same_model(tmp_path: Path) -> None:
    provider = FlakyProvider(failures=2)
    engine = make_engine(provider)
    sink = NoticeSink()

    summary = engine.run_turn(Session.new(tmp_path), "hi", sink=sink)

    assert summary.stop_reason == "end_turn"
    assert provider.calls == 3
    assert any("重试" in text for text in sink.notices)


def test_non_retryable_failure_does_not_retry(tmp_path: Path) -> None:
    provider = FlakyProvider(failures=1, retryable=False)
    engine = make_engine(provider)

    summary = engine.run_turn(
        Session.new(tmp_path), "hi", sink=NullSink()
    )

    assert summary.stop_reason == "error"
    assert provider.calls == 1


def test_gives_up_after_retry_budget(tmp_path: Path) -> None:
    provider = FlakyProvider(failures=9)
    engine = make_engine(provider)
    engine.same_model_retries = 1  # one retry -> two total attempts

    summary = engine.run_turn(
        Session.new(tmp_path), "hi", sink=NullSink()
    )

    assert summary.stop_reason == "error"
    assert provider.calls == 2
