from __future__ import annotations

from pathlib import Path
from typing import Iterator

from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import (
    ModelEvent,
    ModelRequest,
    StopEvent,
    TextDelta,
    ToolCall,
    ToolUse,
)
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.agent import AgentTool
from codingagent.tools.registry import ToolRegistry


class SubagentProvider:
    """Routes by the last user message: parent turn, sub task, parent finish."""

    name = "subagent-test"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        last = request.messages[-1].text()
        if last.strip() == "go":
            yield ToolUse(
                ToolCall(id="c1", name="Agent", arguments={"prompt": "explore the repo"})
            )
            yield StopEvent("tool_use")
        elif "explore the repo" in last:
            yield TextDelta("子代理结论：代码在 src/")
            yield StopEvent("end_turn")
        else:
            yield TextDelta("最终回答")
            yield StopEvent("end_turn")


def test_agent_tool_runs_an_isolated_session(tmp_path: Path) -> None:
    engine = Engine(
        SubagentProvider(), ToolRegistry([AgentTool()]), Policy(mode=FULL_ACCESS)
    )
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "go")

    assert summary.tool_calls == 1
    result = session.messages[2].blocks[0]
    assert "子代理结论" in result.content
    assert session.messages[-1].text() == "最终回答"
    # The parent session must not contain the sub-agent's own messages.
    assert len(session.messages) == 4


def test_agent_tool_errors_without_runner(tmp_path: Path) -> None:
    from codingagent.tools.base import ToolContext

    context = ToolContext(workspace=tmp_path)
    result = AgentTool().execute({"prompt": "x"}, context)
    assert result.is_error


class ParallelProvider:
    name = "parallel-test"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        last = request.messages[-1].text()
        if last.strip() == "go":
            yield ToolUse(
                ToolCall(
                    id="c1",
                    name="Agent",
                    arguments={
                        "tasks": [
                            {"name": "A", "prompt": "alpha task"},
                            {"name": "B", "prompt": "beta task"},
                        ]
                    },
                )
            )
            yield StopEvent("tool_use")
        elif "alpha" in last:
            yield TextDelta("result-alpha")
            yield StopEvent("end_turn")
        elif "beta" in last:
            yield TextDelta("result-beta")
            yield StopEvent("end_turn")
        else:
            yield TextDelta("done")
            yield StopEvent("end_turn")


def test_agent_runs_parallel_tasks(tmp_path: Path) -> None:
    engine = Engine(
        ParallelProvider(), ToolRegistry([AgentTool()]), Policy(mode=FULL_ACCESS)
    )
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "go")

    assert summary.tool_calls == 1
    result = session.messages[2].blocks[0]
    assert "## A" in result.content
    assert "## B" in result.content
    assert "result-alpha" in result.content
    assert "result-beta" in result.content
