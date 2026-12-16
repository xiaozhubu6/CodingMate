"""Authorization: one place decides whether a tool call may run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from codingagent.security.approval_tokens import ApprovalTokenStore
from codingagent.security.policy_engine import PolicyEngine

DecisionKind = Literal["allow", "deny", "ask"]

READ_ONLY = "read_only"
WORKSPACE_WRITE = "workspace_write"
FULL_ACCESS = "full_access"
MODES = (READ_ONLY, WORKSPACE_WRITE, FULL_ACCESS)


class AuthorizableTool(Protocol):
    name: str
    read_only: bool

    def validate(self, args: dict[str, Any]) -> str | None: ...


def tool_is_read_only(tool: Any, args: dict[str, Any] | None = None) -> bool:
    """Whether running ``tool`` with ``args`` can change anything outside.

    Most tools are statically one or the other. Tools that take a raw statement
    (SQL, Redis command, remote shell) declare ``read_only_for(args)`` so a
    ``SELECT`` runs silently while an ``UPDATE`` is still asked about.
    """
    if args is not None:
        per_call = getattr(tool, "read_only_for", None)
        if per_call is not None:
            return bool(per_call(args))
    return bool(getattr(tool, "read_only", False))


@dataclass(frozen=True)
class Decision:
    kind: DecisionKind
    reason: str = ""


def approval_action(args: dict[str, Any] | None) -> str:
    """Scope session/token approvals. Tools with an ``action`` field (Browser、Docker)
    remember each action separately so approving click does not unlock eval."""
    if args and args.get("action"):
        return str(args["action"])
    return "invoke"


class ApprovalMemory:
    """Per-session allow decisions, optionally scoped by tool action."""

    def __init__(self) -> None:
        self._allowed: set[str] = set()

    @staticmethod
    def _key(tool_name: str, action: str = "invoke") -> str:
        return f"{tool_name}:{action or 'invoke'}"

    def remember(self, tool_name: str, action: str = "invoke") -> None:
        self._allowed.add(self._key(tool_name, action))

    def forget_all(self) -> None:
        self._allowed.clear()

    def contains(self, tool_name: str, action: str = "invoke") -> bool:
        return self._key(tool_name, action) in self._allowed


@dataclass
class Policy:
    mode: str = WORKSPACE_WRITE
    rules: dict[str, str] = field(default_factory=dict)
    approvals: ApprovalMemory = field(default_factory=ApprovalMemory)
    engine: PolicyEngine = field(default_factory=PolicyEngine)
    tokens: ApprovalTokenStore | None = None
    workspace: Path | None = None

    def authorize(self, tool: AuthorizableTool, args: dict[str, Any]) -> Decision:
        veto = tool.validate(args)
        if veto:
            return Decision("deny", veto)

        rule = self.rules.get(tool.name)
        if rule == "deny":
            return Decision("deny", "该工具被配置禁用")

        engine_action = self.engine.decide(tool.name, args, self.workspace)
        if engine_action == "deny":
            return Decision("deny", "策略规则禁止该操作")
        if engine_action == "allow":
            return Decision("allow", "策略规则允许")
        if engine_action == "ask":
            return Decision("ask", "策略规则要求确认")

        scoped = approval_action(args)
        if rule == "allow":
            return Decision("allow")
        if self.tokens is not None and self.tokens.matches(
            tool.name, scoped, consume=True
        ):
            return Decision("allow", "已审批令牌允许")
        if self.approvals.contains(tool.name, scoped):
            return Decision("allow", "本会话已授权")

        if self.mode == FULL_ACCESS:
            return Decision("allow")
        if tool_is_read_only(tool, args):
            return Decision("allow")
        if self.mode == READ_ONLY:
            return Decision("deny", "只读模式不允许修改文件或执行命令")
        return Decision("ask", "需要确认")
