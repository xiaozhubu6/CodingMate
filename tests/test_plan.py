from __future__ import annotations

from pathlib import Path
from typing import Iterator

from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import (
    ModelEvent,
    TextDelta,
    ModelRequest,
    StopEvent,
    ToolCall,
    ToolUse,
)
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.base import ToolContext
from codingagent.tools.base import BaseTool, ToolResult
from codingagent.tools.files import WriteTool
from codingagent.tools.plan import EnterPlanModeTool, ExitPlanModeTool
from codingagent.tools.registry import ToolRegistry


def test_enter_plan_mode_sets_state(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    result = EnterPlanModeTool().execute({}, ctx)
    assert not result.is_error
    assert ctx.state["plan_mode"] is True
    assert "只读" in result.output


def test_exit_plan_mode_with_approval(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path, state={"plan_mode": True})
    ctx.ask_user = lambda payload: {"是否按这个计划执行？": "批准执行"}
    result = ExitPlanModeTool().execute({"plan": "改 a.py 并跑测试"}, ctx)
    assert not result.is_error
    assert ctx.state["plan_mode"] is False


def test_exit_plan_mode_can_be_declined(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path, state={"plan_mode": True})
    ctx.ask_user = lambda payload: {"q": "继续规划"}
    result = ExitPlanModeTool().execute({"plan": "草案"}, ctx)
    assert not result.is_error
    assert ctx.state["plan_mode"] is True


def test_exit_plan_mode_requires_a_plan(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    assert ExitPlanModeTool().execute({"plan": "  "}, ctx).is_error


class WriteOnce:
    name = "write-once"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        yield ToolUse(
            ToolCall(id="c1", name="Write", arguments={"path": "a.txt", "content": "x"})
        )
        yield StopEvent("tool_use")


def test_plan_mode_blocks_writes(tmp_path: Path) -> None:
    engine = Engine(
        WriteOnce(), ToolRegistry([WriteTool()]), Policy(mode=FULL_ACCESS)
    )
    engine.state["plan_mode"] = True
    session = Session.new(tmp_path)

    engine.run_turn(session, "write")

    result = session.messages[2].blocks[0]
    assert result.is_error
    assert "计划模式" in result.content
    assert not (tmp_path / "a.txt").exists()


class ConditionalTool(BaseTool):
    """按参数决定只读与否，计划模式下只放行只读那部分。"""

    name = "OpsLike"
    read_only = False

    def __init__(self) -> None:
        self.ran: list[str] = []

    def read_only_for(self, args) -> bool:
        return str(args.get("sql", "")).strip().upper().startswith("SELECT")

    def execute(self, args, ctx) -> ToolResult:
        self.ran.append(args["sql"])
        return ToolResult("ok")


class ReadThenWriteThenText:
    def __init__(self) -> None:
        self.calls = 0

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        self.calls += 1
        if self.calls == 1:
            yield ToolUse(ToolCall(id="c1", name="OpsLike", arguments={"sql": "SELECT 1"}))
            yield ToolUse(ToolCall(id="c2", name="OpsLike", arguments={"sql": "DELETE FROM t"}))
            yield StopEvent("tool_use")
        else:
            yield TextDelta("查清了")
            yield StopEvent("end_turn")


def test_plan_mode_allows_conditional_reads(tmp_path: Path) -> None:
    tool = ConditionalTool()
    engine = Engine(
        ReadThenWriteThenText(), ToolRegistry([tool]), Policy(mode=FULL_ACCESS)
    )
    engine.state["plan_mode"] = True
    session = Session.new(tmp_path)

    engine.run_turn(session, "查一下")

    assert tool.ran == ["SELECT 1"]
    results = session.messages[2].blocks
    assert not results[0].is_error
    assert results[1].is_error and "计划模式" in results[1].content
