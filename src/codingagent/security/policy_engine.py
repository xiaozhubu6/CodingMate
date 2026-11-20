"""Declarative policy rules evaluated before the permission mode.

Rules are matched by priority (highest first); the first match wins. This sits
above the legacy tool→allow/deny/ask map and below hard tool validation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

ACTIONS = ("allow", "deny", "ask")


@dataclass
class PolicyRule:
    name: str
    action: str
    priority: int = 0
    tool: str = "*"
    path_prefix: str = ""
    command_contains: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PolicyRule | None":
        action = str(data.get("action", "")).lower()
        if action not in ACTIONS:
            return None
        return cls(
            name=str(data.get("name") or data.get("tool") or "rule"),
            action=action,
            priority=int(data.get("priority", 0)),
            tool=str(data.get("tool", "*")),
            path_prefix=str(data.get("path_prefix", "")),
            command_contains=str(data.get("command_contains", "")),
        )

    def matches(
        self, tool_name: str, args: dict[str, Any], workspace: Path | None = None
    ) -> bool:
        if not fnmatch(tool_name.lower(), self.tool.lower()):
            return False
        if self.path_prefix:
            path = args.get("path") or args.get("file_path") or ""
            if not path:
                return False
            if workspace is None:
                if not str(path).startswith(self.path_prefix):
                    return False
            else:
                candidate = Path(str(path))
                if not candidate.is_absolute():
                    candidate = workspace / candidate
                prefix = Path(self.path_prefix)
                if not prefix.is_absolute():
                    prefix = workspace / prefix
                if not candidate.resolve().is_relative_to(prefix.resolve()):
                    return False
        if self.command_contains:
            command = str(args.get("command") or "")
            if self.command_contains not in command:
                return False
        return True


def parse_rules(raw: list[dict[str, Any]]) -> list[PolicyRule]:
    rules = [PolicyRule.from_dict(item) for item in raw if isinstance(item, dict)]
    return [rule for rule in rules if rule is not None]


@dataclass
class PolicyEngine:
    rules: list[PolicyRule] = field(default_factory=list)

    def decide(
        self, tool_name: str, args: dict[str, Any], workspace: Path | None = None
    ) -> str | None:
        for rule in sorted(self.rules, key=lambda r: r.priority, reverse=True):
            if rule.matches(tool_name, args, workspace):
                return rule.action
        return None
