"""Lifecycle hooks.

Hooks are shell commands configured in JSON. The command receives one JSON
object on stdin and may answer with JSON on stdout:

    {"permissionDecision": "deny", "permissionDecisionReason": "..."}
    {"updatedInput": {...}}
    {"additionalContext": "..."}

A non-zero exit is treated as a denial.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from codingagent.models import ToolCall

EVENTS = ("PreToolUse", "PostToolUse", "UserPromptSubmit", "Stop")


@dataclass
class HookResult:
    allow: bool = True
    reason: str = ""
    updated_input: dict | None = None
    additional_context: str = ""


class HookRunner(Protocol):
    def pre_tool_use(self, call: ToolCall) -> HookResult: ...
    def post_tool_use(self, call: ToolCall, output: str, is_error: bool) -> HookResult: ...
    def user_prompt_submit(self, prompt: str) -> HookResult: ...
    def stop(self, summary: Any) -> HookResult: ...


class NoHooks:
    def pre_tool_use(self, call: ToolCall) -> HookResult:
        return HookResult()

    def post_tool_use(self, call: ToolCall, output: str, is_error: bool) -> HookResult:
        return HookResult()

    def user_prompt_submit(self, prompt: str) -> HookResult:
        return HookResult()

    def stop(self, summary: Any) -> HookResult:
        return HookResult()


@dataclass
class HookEntry:
    event: str
    command: str
    matcher: str = ""
    timeout: int = 30


def parse_hooks(data: dict[str, Any]) -> list[HookEntry]:
    entries: list[HookEntry] = []
    for event in EVENTS:
        for raw in data.get(event) or []:
            if isinstance(raw, str):
                entries.append(HookEntry(event=event, command=raw))
            elif isinstance(raw, dict) and raw.get("command"):
                entries.append(
                    HookEntry(
                        event=event,
                        command=str(raw["command"]),
                        matcher=str(raw.get("matcher", "")),
                        timeout=int(raw.get("timeout", 30)),
                    )
                )
    return entries


def load_hooks(workspace: Path) -> list[HookEntry]:
    """Merge global hooks with workspace hooks; both may exist."""
    entries: list[HookEntry] = []
    for path in (
        Path.home() / ".codingagent" / "hooks.json",
        workspace / ".codingagent" / "hooks.json",
    ):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            entries.extend(parse_hooks(data))
    return entries


class ShellHooks:
    def __init__(self, entries: list[HookEntry]):
        self.entries = entries

    @classmethod
    def from_workspace(cls, workspace: Path) -> "ShellHooks | None":
        entries = load_hooks(workspace)
        return cls(entries) if entries else None

    def _run(self, event: str, payload: dict[str, Any], tool_name: str = "") -> HookResult:
        result = HookResult()
        for entry in self.entries:
            if entry.event != event:
                continue
            if entry.matcher and tool_name and not re.search(entry.matcher, tool_name):
                continue
            try:
                proc = subprocess.run(
                    entry.command,
                    shell=True,
                    input=json.dumps(payload, ensure_ascii=False),
                    capture_output=True,
                    text=True,
                    timeout=entry.timeout,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                return HookResult(allow=False, reason=f"hook 执行失败：{exc}")
            if proc.returncode != 0:
                return HookResult(
                    allow=False,
                    reason=f"hook 退出码 {proc.returncode}：{proc.stderr.strip()[:500]}",
                )
            answer = proc.stdout.strip()
            if not answer:
                continue
            try:
                parsed = json.loads(answer)
            except json.JSONDecodeError:
                result.additional_context += answer + "\n"
                continue
            if not isinstance(parsed, dict):
                continue
            decision = parsed.get("permissionDecision") or parsed.get("decision")
            if decision in ("deny", "block"):
                return HookResult(
                    allow=False,
                    reason=str(
                        parsed.get("permissionDecisionReason")
                        or parsed.get("reason")
                        or "hook 拒绝"
                    ),
                )
            if isinstance(parsed.get("updatedInput"), dict):
                result.updated_input = parsed["updatedInput"]
            if parsed.get("additionalContext"):
                result.additional_context += str(parsed["additionalContext"]) + "\n"
        return result

    def pre_tool_use(self, call: ToolCall) -> HookResult:
        return self._run(
            "PreToolUse",
            {"event": "PreToolUse", "tool_name": call.name, "tool_input": call.arguments},
            tool_name=call.name,
        )

    def post_tool_use(self, call: ToolCall, output: str, is_error: bool) -> HookResult:
        return self._run(
            "PostToolUse",
            {
                "event": "PostToolUse",
                "tool_name": call.name,
                "tool_input": call.arguments,
                "tool_output": output,
                "is_error": is_error,
            },
            tool_name=call.name,
        )

    def user_prompt_submit(self, prompt: str) -> HookResult:
        return self._run("UserPromptSubmit", {"event": "UserPromptSubmit", "prompt": prompt})

    def stop(self, summary: Any) -> HookResult:
        return self._run("Stop", {"event": "Stop", "summary": str(summary)})
