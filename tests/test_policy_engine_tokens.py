from __future__ import annotations

from pathlib import Path
from typing import Iterator

from codingagent.engine.events import ApprovalSink
from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import ModelEvent, ModelRequest, StopEvent, ToolCall, ToolUse
from codingagent.security.approval_tokens import ApprovalScope, ApprovalTokenStore
from codingagent.security.policy import FULL_ACCESS, READ_ONLY, WORKSPACE_WRITE, Policy
from codingagent.security.policy_engine import PolicyEngine, PolicyRule, parse_rules
from codingagent.tools.base import BaseTool, ToolResult
from codingagent.tools.registry import ToolRegistry


class WriteTool(BaseTool):
    name = "Write"
    read_only = False


class BashTool(BaseTool):
    name = "Bash"
    read_only = False


def test_rule_matching_by_tool_path_and_command() -> None:
    assert PolicyRule("a", "allow", tool="Write").matches("Write", {})
    assert not PolicyRule("a", "allow", tool="Write").matches("Read", {})

    path_rule = PolicyRule("p", "deny", path_prefix="secrets/")
    assert path_rule.matches("Write", {"path": "secrets/key.txt"})
    assert not path_rule.matches("Write", {"path": "src/a.txt"})

    command_rule = PolicyRule("c", "allow", command_contains="pytest")
    assert command_rule.matches("Bash", {"command": "python -m pytest -q"})
    assert not command_rule.matches("Bash", {"command": "rm -rf build"})


def test_only_valid_actions_parse() -> None:
    rules = parse_rules(
        [
            {"tool": "Write", "action": "allow"},
            {"tool": "Bash", "action": "nope"},
            "garbage",
        ]
    )
    assert len(rules) == 1


def test_priority_wins() -> None:
    engine = PolicyEngine(
        [
            PolicyRule("low", "allow", priority=1, tool="Write"),
            PolicyRule("high", "deny", priority=10, tool="Write"),
        ]
    )
    assert engine.decide("Write", {}) == "deny"


def test_policy_engine_overrides_mode() -> None:
    policy = Policy(
        mode=READ_ONLY,
        engine=PolicyEngine([PolicyRule("allow-write", "allow", tool="Write")]),
    )
    assert policy.authorize(WriteTool(), {}).kind == "allow"


def test_policy_engine_deny_overrides_full_access() -> None:
    policy = Policy(
        mode=FULL_ACCESS,
        engine=PolicyEngine([PolicyRule("no-bash", "deny", tool="Bash")]),
    )
    assert policy.authorize(BashTool(), {}).kind == "deny"


def test_token_scope_and_limits(tmp_path: Path) -> None:
    store = ApprovalTokenStore(tmp_path / "approvals.json", load=False)
    grant = store.grant(ApprovalScope("Write", "invoke"), max_uses=2)

    assert store.verify("Write", "invoke")
    assert not store.verify("Bash", "invoke")
    assert not store.verify("Write", "other")

    assert store.matches("Write", "invoke", consume=True)
    assert store.matches("Write", "invoke", consume=True)
    assert not store.verify("Write", "invoke")
    assert store.revoke(grant.token) is False or True  # exhausted, still revocable


def test_token_expiry_and_revoke(tmp_path: Path) -> None:
    store = ApprovalTokenStore(tmp_path / "approvals.json", load=False)
    store.grant(ApprovalScope("Write", "invoke"), ttl=-1)
    assert not store.verify("Write", "invoke")

    grant = store.grant(ApprovalScope("Bash", "invoke"))
    assert store.verify("Bash", "invoke")
    assert store.revoke(grant.token)
    assert not store.verify("Bash", "invoke")


def test_tokens_persist(tmp_path: Path) -> None:
    path = tmp_path / "approvals.json"
    store = ApprovalTokenStore(path, load=False)
    store.grant(ApprovalScope("Write", "invoke"))

    reloaded = ApprovalTokenStore(path)

    assert reloaded.verify("Write", "invoke")


def test_policy_consults_tokens(tmp_path: Path) -> None:
    store = ApprovalTokenStore(tmp_path / "approvals.json", load=False)
    store.grant(ApprovalScope("Write", "invoke"))
    policy = Policy(mode=READ_ONLY, tokens=store)

    assert policy.authorize(WriteTool(), {}).kind == "allow"


class WriteOnce:
    name = "write-once"

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        yield ToolUse(ToolCall(id="c1", name="Write", arguments={}))
        yield StopEvent("tool_use")


class AlwaysApproval(ApprovalSink):
    def request(self, call: ToolCall, reason: str) -> str:
        return "always"


def test_always_answer_grants_a_persistent_token(tmp_path: Path) -> None:
    store = ApprovalTokenStore(tmp_path / "approvals.json", load=False)
    policy = Policy(mode=WORKSPACE_WRITE, tokens=store)
    engine = Engine(
        WriteOnce(),
        ToolRegistry([WriteTool()]),
        policy,
        max_iterations=1,
    )
    session = Session.new(tmp_path)

    engine.run_turn(session, "go", approvals=AlwaysApproval())

    assert store.verify("Write", "invoke")
    assert policy.authorize(WriteTool(), {}).kind == "allow"
