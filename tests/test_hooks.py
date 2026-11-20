from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import Iterator

from codingagent.engine.hooks import HookEntry, ShellHooks, parse_hooks
from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import ModelEvent, ModelRequest, StopEvent, TextDelta, ToolCall, ToolUse
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.base import BaseTool, ToolResult
from codingagent.tools.registry import ToolRegistry


class Echo(BaseTool):
    name = "Echo"
    read_only = True

    def execute(self, args, ctx):
        return ToolResult(f"echo:{args.get('x', '')}")


class OneToolCall:
    name = "scripted"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        yield ToolUse(ToolCall(id="c1", name="Echo", arguments={"x": "original"}))
        yield StopEvent("tool_use")


def hook_script(tmp_path: Path, body: str) -> str:
    path = tmp_path / "hook.py"
    path.write_text(body, encoding="utf-8")
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(path))}"


def run_with_hook(tmp_path: Path, body: str) -> Session:
    hooks = ShellHooks([HookEntry(event="PreToolUse", command=hook_script(tmp_path, body))])
    engine = Engine(
        OneToolCall(), ToolRegistry([Echo()]), Policy(mode=FULL_ACCESS), hooks=hooks
    )
    session = Session.new(tmp_path)
    engine.run_turn(session, "go")
    return session


def test_parse_hooks_accepts_strings_and_objects() -> None:
    entries = parse_hooks(
        {
            "PreToolUse": ["echo hi", {"command": "echo x", "matcher": "Bash"}],
            "NopeEvent": ["ignored"],
        }
    )
    assert len(entries) == 2
    assert entries[0].event == "PreToolUse"
    assert entries[1].matcher == "Bash"


def test_hook_deny_blocks_the_tool(tmp_path: Path) -> None:
    session = run_with_hook(
        tmp_path,
        "import json,sys; json.load(sys.stdin); "
        "print(json.dumps({'permissionDecision':'deny','permissionDecisionReason':'blocked by hook'}))",
    )
    result = session.messages[2].blocks[0]
    assert result.is_error
    assert "hook 拒绝" in result.content


def test_hook_can_rewrite_input(tmp_path: Path) -> None:
    session = run_with_hook(
        tmp_path,
        "import json,sys; json.load(sys.stdin); "
        "print(json.dumps({'updatedInput': {'x': 'rewritten'}}))",
    )
    result = session.messages[2].blocks[0]
    assert result.content == "echo:rewritten"


def test_hook_failure_is_a_denial(tmp_path: Path) -> None:
    session = run_with_hook(tmp_path, "import sys; sys.exit(3)")
    result = session.messages[2].blocks[0]
    assert result.is_error
    assert "hook 退出码" in result.content


def test_post_hook_context_is_appended(tmp_path: Path) -> None:
    hooks = ShellHooks(
        [
            HookEntry(
                event="PostToolUse",
                command=hook_script(
                    tmp_path,
                    "import json,sys; json.load(sys.stdin); "
                    "print(json.dumps({'additionalContext':'lint ok'}))",
                ),
            )
        ]
    )
    engine = Engine(
        OneToolCall(), ToolRegistry([Echo()]), Policy(mode=FULL_ACCESS), hooks=hooks
    )
    session = Session.new(tmp_path)
    engine.run_turn(session, "go")
    assert "lint ok" in session.messages[2].blocks[0].content


def test_user_prompt_hook_can_block_the_turn(tmp_path: Path) -> None:
    hooks = ShellHooks(
        [
            HookEntry(
                event="UserPromptSubmit",
                command=hook_script(
                    tmp_path,
                    "import json,sys; json.load(sys.stdin); "
                    "print(json.dumps({'decision':'block','reason':'not now'}))",
                ),
            )
        ]
    )
    engine = Engine(
        OneToolCall(), ToolRegistry([Echo()]), Policy(mode=FULL_ACCESS), hooks=hooks
    )
    session = Session.new(tmp_path)

    summary = engine.run_turn(session, "go")

    assert summary.stop_reason == "hook_denied"
    assert session.messages == []
