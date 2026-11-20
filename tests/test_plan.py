from __future__ import annotations

from pathlib import Path
from typing import Iterator

from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import (
    ModelEvent,
    ModelRequest,
    StopEvent,
    ToolCall,
    ToolUse,
)
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.base import ToolContext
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
