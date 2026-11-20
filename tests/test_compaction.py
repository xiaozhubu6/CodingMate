from __future__ import annotations

from pathlib import Path
from typing import Iterator

from codingagent.engine.compaction import (
    PLACEHOLDER,
    compact_with_model,
    estimate_tokens,
    find_split,
    trim_old_tool_results,
)
from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import (
    Block,
    Message,
    ModelEvent,
    ModelRequest,
    StopEvent,
    TextDelta,
)
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.base import BaseTool, ToolResult
from codingagent.tools.registry import ToolRegistry


class Summarizer:
    name = "summarizer"

    def __init__(self) -> None:
        self.summary_requests = 0

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        if "上下文压缩器" in request.system:
            self.summary_requests += 1
            yield TextDelta("用户想改 auth.py，已经完成两步。")
        else:
            yield TextDelta("ok")
        yield StopEvent("end_turn")


class Echo(BaseTool):
    name = "Echo"
    read_only = True

    def execute(self, args, ctx):
        return ToolResult("x" * 4000)


def build_session(tmp_path: Path, turns: int) -> Session:
    session = Session.new(tmp_path)
    for i in range(turns):
        session.messages.append(Message.user_text(f"问题 {i} " + "y" * 800))
        session.messages.append(
            Message(role="assistant", blocks=[Block(type="text", text="答案 " + "z" * 800)])
        )
    return session


def test_find_split_lands_on_a_user_turn(tmp_path: Path) -> None:
    session = build_session(tmp_path, 12)
    split = find_split(session.messages, keep_recent=8)
    assert split > 0
    assert session.messages[split].role == "user"


def test_trim_replaces_old_tool_output(tmp_path: Path) -> None:
    session = Session.new(tmp_path)
    session.messages = [
        Message.tool_results([Block.tool_result_block(f"c{i}", "x" * 500)])
        for i in range(12)
    ]
    changed = trim_old_tool_results(session, keep_recent=8)
    assert changed == 4
    assert session.messages[0].blocks[0].content == PLACEHOLDER
    assert session.messages[-1].blocks[0].content != PLACEHOLDER


def test_compact_replaces_history_with_summary(tmp_path: Path) -> None:
    session = build_session(tmp_path, 20)
    provider = Summarizer()
    before = len(session.messages)

    ok = compact_with_model(provider, session, model="test", keep_recent=8)

    assert ok
    assert provider.summary_requests == 1
    assert len(session.messages) < before
    assert session.messages[0].blocks[0].text.startswith("[上下文压缩摘要]")


class FirstTurnTools:
    """First request returns a tool call; later requests return text."""

    name = "first-turn-tools"

    def __init__(self) -> None:
        self.calls = 0
        self.summary_requests = 0

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        if "上下文压缩器" in request.system:
            self.summary_requests += 1
            yield TextDelta("摘要")
            yield StopEvent("end_turn")
            return
        self.calls += 1
        if self.calls == 1:
            from codingagent.models import ToolCall, ToolUse

            yield ToolUse(ToolCall(id="c1", name="Echo", arguments={}))
            yield StopEvent("tool_use")
        else:
            yield TextDelta("done")
            yield StopEvent("end_turn")


def test_engine_auto_compacts_over_threshold(tmp_path: Path) -> None:
    provider = FirstTurnTools()
    engine = Engine(
        provider,
        ToolRegistry([Echo()]),
        Policy(mode=FULL_ACCESS),
        compact_threshold=1000,
    )
    session = build_session(tmp_path, 10)
    engine.state["seeded"] = True

    summary = engine.run_turn(session, "continue", model="test")

    assert summary.compacted
    assert provider.summary_requests == 1
    assert summary.iterations == 2


def test_estimate_grows_with_content(tmp_path: Path) -> None:
    small = Session.new(tmp_path)
    small.messages = [Message.user_text("hi")]
    big = Session.new(tmp_path)
    big.messages = [Message.user_text("hi" * 1000)]
    assert estimate_tokens(big) > estimate_tokens(small)
