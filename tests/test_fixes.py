from __future__ import annotations

from pathlib import Path
from typing import Iterator

from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.engine.loop import Engine
from codingagent.engine.memory_store import MemoryStore
from codingagent.engine.session import Session
from codingagent.models import (
    Block,
    Message,
    ModelEvent,
    ModelRequest,
    StopEvent,
    TextDelta,
    ToolCall,
    ToolUse,
)
from codingagent.security.approval_tokens import ApprovalScope, ApprovalTokenStore
from codingagent.security.policy import READ_ONLY, Policy
from codingagent.security.policy_engine import PolicyEngine, PolicyRule
from codingagent.tools.base import BaseTool
from codingagent.tools.registry import ToolRegistry
from codingagent.tools.todo import TodoWriteTool


class WriteTool(BaseTool):
    name = "Write"
    read_only = False


def test_token_uses_are_consumed(tmp_path: Path) -> None:
    store = ApprovalTokenStore(tmp_path / "a.json", load=False)
    store.grant(ApprovalScope("Write", "invoke"), max_uses=1)
    policy = Policy(mode=READ_ONLY, tokens=store)

    assert policy.authorize(WriteTool(), {}).kind == "allow"
    assert policy.authorize(WriteTool(), {}).kind == "deny"


def test_fork_cut_never_splits_a_tool_pair(tmp_path: Path) -> None:
    session = Session.new(tmp_path)
    session.messages = [
        Message.user_text("a"),
        Message(
            role="assistant",
            blocks=[Block(type="tool_use", id="c1", name="Read")],
        ),
        Message.tool_results([Block.tool_result_block("c1", "x")]),
        Message(role="assistant", blocks=[Block.text_block("done")]),
        Message.user_text("b"),
    ]

    unsafe = session.fork(at=2)
    safe = session.fork(at=3)

    assert len(unsafe.messages) == 1
    assert not any(
        block.type == "tool_use" for block in unsafe.messages[0].blocks
    )
    assert len(safe.messages) == 3


def test_fallback_models_are_resolved_and_provider_filtered(tmp_path: Path) -> None:
    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(tmp_path / "config.json"),
        fallback_models=["sonnet", "grok"],
    )
    controller = AgentController(settings)
    try:
        assert controller._compatible_fallbacks() == ["claude-sonnet-5-5"]

        settings.provider = "openai"
        settings.compat_profile = "xai"
        settings.fallback_models = ["grok", "sonnet", "kimi"]
        controller.apply_settings(settings)

        assert controller._compatible_fallbacks() == ["grok-3"]
    finally:
        controller.shutdown()


def test_system_prompt_refreshes_after_memory_write(tmp_path: Path) -> None:
    controller = AgentController(
        Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    )
    try:
        store = MemoryStore(tmp_path / "memory")
        controller.memory = store
        store.write(
            "user/prefs.md",
            "---\nname: 偏好\ndescription: 简短\ntype: user\n---\n\n正文\n",
        )
        assert "记忆索引" not in controller.engine.system_prompt

        controller.refresh_system_prompt()

        assert "记忆索引" in controller.engine.system_prompt
    finally:
        controller.shutdown()


def test_path_prefix_is_normalized_against_workspace(tmp_path: Path) -> None:
    engine = PolicyEngine([PolicyRule("secrets", "deny", path_prefix="secrets/")])

    assert engine.decide("Write", {"path": "secrets/key.txt"}, tmp_path) == "deny"
    assert engine.decide("Write", {"path": "./secrets/key.txt"}, tmp_path) == "deny"
    assert engine.decide("Write", {"path": "src/../secrets/key.txt"}, tmp_path) == "deny"
    assert engine.decide("Write", {"path": "src/key.txt"}, tmp_path) is None


class TodoProvider:
    name = "todo-provider"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        text = request.messages[-1].text()
        yield ToolUse(
            ToolCall(
                id="c1",
                name="TodoWrite",
                arguments={"todos": [{"content": text, "status": "pending"}]},
            )
        )
        yield StopEvent("tool_use")


def test_session_state_is_isolated_between_sessions(tmp_path: Path) -> None:
    engine = Engine(
        TodoProvider(),
        ToolRegistry([TodoWriteTool()]),
        Policy(mode=READ_ONLY),
        max_iterations=1,
    )
    session_a = Session.new(tmp_path)
    session_b = Session.new(tmp_path)

    engine.run_turn(session_a, "a")
    engine.run_turn(session_b, "b")

    assert engine._session_state(session_a.id)["todos"][0]["content"] == "a"
    assert engine._session_state(session_b.id)["todos"][0]["content"] == "b"


class Echo(BaseTool):
    name = "Echo"
    read_only = True

    def execute(self, args, ctx):
        from codingagent.tools.base import ToolResult

        return ToolResult("ok")


def test_system_prompt_is_rebuilt_for_each_request(tmp_path: Path) -> None:
    state = {"version": "one"}
    seen: list[str] = []

    class Provider:
        name = "prompt-provider"

        def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
            seen.append(request.system)
            if len(seen) == 1:
                state["version"] = "two"
                yield ToolUse(ToolCall(id="c1", name="Echo", arguments={}))
                yield StopEvent("tool_use")
            else:
                yield TextDelta("done")
                yield StopEvent("end_turn")

    engine = Engine(
        Provider(),
        ToolRegistry([Echo()]),
        Policy(mode=READ_ONLY),
        system_prompt="stale",
        system_prompt_fn=lambda: state["version"],
    )

    engine.run_turn(Session.new(tmp_path), "go")

    assert seen == ["one", "two"]


def test_plan_mode_is_per_session(tmp_path: Path) -> None:
    class WriteOnce:
        name = "write-once"

        def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
            yield ToolUse(
                ToolCall(
                    id="c1",
                    name="Write",
                    arguments={"path": "a.txt", "content": "x"},
                )
            )
            yield StopEvent("tool_use")

    engine = Engine(WriteOnce(), ToolRegistry([WriteTool()]), Policy(mode=READ_ONLY))
    a = Session.new(tmp_path)
    b = Session.new(tmp_path)
    engine._session_state(a.id)["plan_mode"] = True

    engine.run_turn(a, "write")
    engine.run_turn(b, "write")

    assert "计划模式" in a.messages[2].blocks[0].content
    assert "计划模式" not in b.messages[2].blocks[0].content
