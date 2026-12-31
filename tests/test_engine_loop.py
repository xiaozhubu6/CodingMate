from __future__ import annotations

import threading
from pathlib import Path
from typing import Iterator

import pytest

from codingagent.engine.events import ApprovalSink, NullSink
from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import (
    Message,
    ModelEvent,
    ModelRequest,
    StopEvent,
    TextDelta,
    ToolCall,
    ToolUse,
    Usage,
    UsageEvent,
)
from codingagent.providers.base import ProviderError
from codingagent.security.policy import FULL_ACCESS, READ_ONLY, WORKSPACE_WRITE, Policy
from codingagent.tools.base import BaseTool, ToolContext, ToolResult
from codingagent.tools.registry import ToolRegistry


class ScriptedProvider:
    name = "fake"

    def __init__(self, script: list[list[ModelEvent]]):
        self.script = list(script)

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        yield from self.script.pop(0)


class EchoTool(BaseTool):
    name = "Echo"
    read_only = True

    def execute(self, args, ctx):
        return ToolResult(f"echo:{args.get('x', '')}")


class WriteLikeTool(BaseTool):
    name = "WriteLike"
    read_only = False
    calls = 0

    def execute(self, args, ctx):
        WriteLikeTool.calls += 1
        return ToolResult("wrote")


class CancelTool(BaseTool):
    name = "Cancel"
    read_only = True

    def execute(self, args, ctx):
        ctx.cancel.set()
        return ToolResult("cancelled")


class FixedApproval(ApprovalSink):
    def __init__(self, answer: str):
        self.answer = answer
        self.requests = 0

    def request(self, call: ToolCall, reason: str) -> str:
        self.requests += 1
        return self.answer


def make_engine(provider, tools, policy=None, workspace=Path("/tmp")) -> Engine:
    engine = Engine(provider, ToolRegistry(tools), policy or Policy(mode=FULL_ACCESS))
    engine.system_prompt = "test"
    return engine


def test_tool_roundtrip_pairs_every_tool_use_with_a_result(tmp_path: Path) -> None:
    provider = ScriptedProvider(
        [
            [
                TextDelta("running"),
                ToolUse(ToolCall(id="call-1", name="Echo", arguments={"x": "hi"})),
                UsageEvent(Usage(input_tokens=10, output_tokens=4)),
                StopEvent("tool_use"),
            ],
            [
                TextDelta("done"),
                UsageEvent(Usage(input_tokens=12, output_tokens=2)),
                StopEvent("end_turn"),
            ],
        ]
    )
    engine = make_engine(provider, [EchoTool()])
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "hello", sink=NullSink())

    assert summary.iterations == 2
    assert summary.tool_calls == 1
    assert summary.stop_reason == "end_turn"
    assert summary.usage.input_tokens == 22

    assert [m.role for m in session.messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assistant = session.messages[1]
    assert any(b.type == "tool_use" and b.id == "call-1" for b in assistant.blocks)
    tool_message = session.messages[2]
    assert len(tool_message.blocks) == 1
    block = tool_message.blocks[0]
    assert block.type == "tool_result"
    assert block.id == "call-1"
    assert block.content == "echo:hi"
    assert not block.is_error


def test_denied_tool_still_returns_a_result(tmp_path: Path) -> None:
    WriteLikeTool.calls = 0
    provider = ScriptedProvider(
        [
            [
                ToolUse(ToolCall(id="c1", name="WriteLike", arguments={})),
                StopEvent("tool_use"),
            ],
            [TextDelta("ok"), StopEvent("end_turn")],
        ]
    )
    engine = make_engine(provider, [WriteLikeTool()], Policy(mode=READ_ONLY))
    session = Session.new(tmp_path)

    engine.run_turn(session, "write", sink=NullSink())

    result = session.messages[2].blocks[0]
    assert result.is_error
    assert "拒绝" in result.content
    assert WriteLikeTool.calls == 0


def test_session_approval_is_remembered_within_the_turn(tmp_path: Path) -> None:
    WriteLikeTool.calls = 0
    provider = ScriptedProvider(
        [
            [
                ToolUse(ToolCall(id="c1", name="WriteLike", arguments={})),
                ToolUse(ToolCall(id="c2", name="WriteLike", arguments={})),
                StopEvent("tool_use"),
            ],
            [TextDelta("ok"), StopEvent("end_turn")],
        ]
    )
    policy = Policy(mode=WORKSPACE_WRITE)
    approvals = FixedApproval("session")
    engine = make_engine(provider, [WriteLikeTool()], policy)
    session = Session.new(tmp_path)

    engine.run_turn(session, "write twice", sink=NullSink(), approvals=approvals)

    assert approvals.requests == 1
    assert WriteLikeTool.calls == 2


def test_interrupt_fills_results_for_remaining_calls(tmp_path: Path) -> None:
    provider = ScriptedProvider(
        [
            [
                ToolUse(ToolCall(id="c1", name="Cancel", arguments={})),
                ToolUse(ToolCall(id="c2", name="Echo", arguments={"x": "second"})),
                StopEvent("tool_use"),
            ],
        ]
    )
    engine = make_engine(provider, [CancelTool(), EchoTool()])
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "go", sink=NullSink())

    assert summary.interrupted
    results = session.messages[2].blocks
    assert [b.id for b in results] == ["c1", "c2"]
    assert results[1].is_error
    assert "中断" in results[1].content


def test_provider_error_is_reported_without_breaking_history(tmp_path: Path) -> None:
    class Broken:
        name = "broken"

        def stream(self, request):
            raise ProviderError("boom")
            yield  # pragma: no cover

    engine = make_engine(Broken(), [EchoTool()])
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "hello", sink=NullSink())

    assert summary.stop_reason == "error"
    assert summary.error is None
    assert [m.role for m in session.messages] == ["user"]


def test_unknown_tool_gets_an_error_result(tmp_path: Path) -> None:
    provider = ScriptedProvider(
        [
            [ToolUse(ToolCall(id="c1", name="Nope", arguments={})), StopEvent("tool_use")],
            [TextDelta("ok"), StopEvent("end_turn")],
        ]
    )
    engine = make_engine(provider, [EchoTool()])
    session = Session.new(tmp_path)

    engine.run_turn(session, "go", sink=NullSink())

    result = session.messages[2].blocks[0]
    assert result.is_error
    assert "未知工具" in result.content


def test_checkpoint_runs_during_the_turn(tmp_path: Path) -> None:
    provider = ScriptedProvider(
        [
            [
                ToolUse(ToolCall(id="call-1", name="Echo", arguments={"x": "hi"})),
                StopEvent("tool_use"),
            ],
            [TextDelta("done"), StopEvent("end_turn")],
        ]
    )
    engine = make_engine(provider, [EchoTool()])
    seen: list[int] = []
    engine.on_checkpoint = lambda session: seen.append(len(session.messages))
    session = Session.new(tmp_path)

    engine.run_turn(session, "hello", sink=NullSink())

    assert seen[0] == 1
    assert 3 in seen
    assert seen[-1] == len(session.messages)


def test_max_iterations_closes_with_a_final_answer(tmp_path: Path) -> None:
    provider = ScriptedProvider(
        [
            [
                ToolUse(ToolCall(id="call-1", name="Echo", arguments={"x": "hi"})),
                StopEvent("tool_use"),
            ],
            [TextDelta("根据已有结果收口"), StopEvent("end_turn")],
        ]
    )
    engine = Engine(
        provider,
        ToolRegistry([EchoTool()]),
        Policy(mode=FULL_ACCESS),
        max_iterations=1,
    )
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "go", sink=NullSink())

    assert summary.stop_reason == "max_iterations"
    assert session.messages[-1].role == "assistant"
    assert "收口" in session.messages[-1].text()
    assert all(block.type != "tool_use" for block in session.messages[-1].blocks)
