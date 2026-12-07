"""Application orchestration: settings + workspace + session + engine."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from codingagent.app import memory, plugins as plugin_store, skills as skill_store
from codingagent.app.ops import close_all as close_ops_sessions
from codingagent.app.ops.store import ConnectionStore
from codingagent.app.settings import Settings
from codingagent.app.telemetry import Telemetry
from codingagent.app.workspace import open_workspace
from codingagent.engine.events import ApprovalSink, EventSink
from codingagent.engine.hooks import ShellHooks, load_hooks, parse_hooks
from codingagent.engine.loop import Engine, TurnSummary
from codingagent.engine.mcp_client import McpManager, load_mcp_config
from codingagent.engine.memory_store import MemoryStore
from codingagent.engine.session import Session, SessionStore
from codingagent.models import Block, Message, ModelRequest, TextDelta
from codingagent.providers.cache import PromptCache
from codingagent.providers.registry import build_provider
from codingagent.security.approval_tokens import ApprovalScope, ApprovalTokenStore
from codingagent.security.policy import Policy
from codingagent.security.policy_engine import PolicyEngine, parse_rules
from codingagent.tools.ask import AskUserQuestionTool
from codingagent.tools.mcp_adapter import McpToolAdapter
from codingagent.tools.mcp_resources import (
    McpAuthTool,
    McpGetPromptTool,
    McpListPromptsTool,
    McpListResourcesTool,
    McpReadResourceTool,
)
from codingagent.tools.plugin_tools import PluginToolAdapter
from codingagent.tools.registry import default_registry
from codingagent.tools.skill import SkillTool

BASE_PROMPT = """你是运行在用户桌面上的编程助手，工作区是 {workspace}。

工作要求：
- 需要了解代码时先用 Read / Glob / Grep，不要凭空猜测。
- 修改文件用 Write / Edit；执行命令用 Bash。
- 多步任务用 TodoWrite 维护清单，避免遗漏。
- 大范围探索可以交给 Agent 子代理，只取回结论。
- 每次只做用户要求的事，不要顺手重构无关代码。
- 回答简洁，先给结论，再给必要的细节。
- 工具失败时如实说明，不要假装成功。
"""


class AgentController:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = SessionStore()
        self.registry = default_registry()
        self.tokens = ApprovalTokenStore()
        self.policy = Policy(
            mode=settings.permission_mode,
            rules=dict(settings.permission_rules),
            engine=PolicyEngine(parse_rules(settings.policy_rules)),
            tokens=self.tokens,
        )
        self.workspace = open_workspace(settings.workspace)
        self.policy.workspace = self.workspace
        self.memory = MemoryStore.for_workspace(self.workspace)
        self.session = Session.new(self.workspace)
        self.ask_user: Callable[[dict[str, Any]], dict[str, Any]] | None = None
        self.skills: dict[str, skill_store.Skill] = {}
        self.plugins: list[plugin_store.Plugin] = []
        self.connections = ConnectionStore()
        # Shared tool state (todo list, skills) survives engine rebuilds.
        self.state: dict[str, Any] = {}
        self.mcp: McpManager | None = None
        self.mcp_errors: list[str] = []
        self._mcp_signature: str = ""
        self._mcp_tool_names: list[str] = []
        self._plugin_tool_names: list[str] = []
        self.telemetry = Telemetry(settings.telemetry)
        self.engine = self._build_engine()

    # -- lifecycle ---------------------------------------------------------

    def _discover_skills(self) -> dict[str, skill_store.Skill]:
        self.plugins = plugin_store.discover()
        extra_dirs = plugin_store.enabled_skill_dirs(
            self.plugins, self.settings.enabled_plugins
        )
        return skill_store.discover(self.workspace, extra_dirs)

    def _start_mcp(self) -> None:
        configs, problems = load_mcp_config(self.workspace)
        signature = hashlib.sha1(
            json.dumps(
                [asdict(config) for config in configs] + [str(self.workspace)],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        self.mcp_errors = list(problems)
        if self.mcp is not None and signature == self._mcp_signature:
            return

        for name in self._mcp_tool_names:
            self.registry.remove(name)
        self._mcp_tool_names = []
        if self.mcp is not None:
            self.mcp.close()
            self.mcp = None
        self._mcp_signature = signature
        if not configs:
            return
        manager = McpManager(configs)
        manager.sampling_handler = self._handle_mcp_sampling
        manager.start()
        self.mcp_errors.extend(manager.errors)
        self.mcp = manager
        for server_name, definition in manager.tool_definitions():
            adapter = McpToolAdapter(manager, server_name, definition)
            self.registry.add(adapter)
            self._mcp_tool_names.append(adapter.name)
        for tool in (
            McpListResourcesTool(),
            McpReadResourceTool(),
            McpListPromptsTool(),
            McpGetPromptTool(),
            McpAuthTool(),
        ):
            self.registry.add(tool)
            self._mcp_tool_names.append(tool.name)

    def _handle_mcp_sampling(self, params: dict[str, Any]) -> dict[str, Any]:
        """Answer a server-initiated sampling/createMessage using our provider."""
        messages: list[Message] = []
        for entry in params.get("messages") or []:
            role = "assistant" if entry.get("role") == "assistant" else "user"
            content = entry.get("content") or {}
            text = content.get("text") if isinstance(content, dict) else str(content)
            messages.append(Message(role=role, blocks=[Block.text_block(str(text or ""))]))
        request = ModelRequest(
            model=self.settings.resolved_model,
            system=str(params.get("systemPrompt") or ""),
            messages=messages,
            max_tokens=int(params.get("maxTokens") or 4096),
            thinking=False,
            effort=None,
        )
        parts: list[str] = []
        for event in self.engine.provider.stream(request):
            if isinstance(event, TextDelta):
                parts.append(event.text)
        return {
            "role": "assistant",
            "content": {"type": "text", "text": "".join(parts)},
            "model": self.settings.resolved_model,
            "stopReason": "endTurn",
        }

    def _register_plugin_tools(self) -> None:
        for name in self._plugin_tool_names:
            self.registry.remove(name)
        self._plugin_tool_names = []
        enabled = set(self.settings.enabled_plugins)
        for plugin in self.plugins:
            if plugin.name not in enabled:
                continue
            for spec in plugin.tools:
                adapter = PluginToolAdapter(plugin.name, spec)
                self.registry.add(adapter)
                self._plugin_tool_names.append(adapter.name)

    def _plugin_hooks(self) -> ShellHooks | None:
        entries = load_hooks(self.workspace)
        enabled = set(self.settings.enabled_plugins)
        for plugin in self.plugins:
            if plugin.name in enabled:
                entries.extend(parse_hooks(plugin.hooks))
        return ShellHooks(entries) if entries else None

    def plugin_commands(self) -> dict[str, dict]:
        enabled = set(self.settings.enabled_plugins)
        commands: dict[str, dict] = {}
        for plugin in self.plugins:
            if plugin.name in enabled:
                commands.update(plugin.commands)
        return commands

    def _compatible_fallbacks(self) -> list[str]:
        """All models share one OpenAI-compatible endpoint, so every fallback works."""
        seen: set[str] = set()
        result = []
        for raw in self.settings.fallback_models:
            name = raw.strip()
            if name and name not in seen and name != self.settings.model:
                seen.add(name)
                result.append(name)
        return result

    def _build_engine(self) -> Engine:
        self.state["sandbox"] = self.settings.sandbox
        self.state["cron_runner"] = self._run_cron_job
        self.state["worker_runner"] = self._run_worker_turn
        self.state["connections"] = self.connections
        self.skills = self._discover_skills()
        self._register_plugin_tools()
        self._start_mcp()

        if self.skills:
            self.registry.add(SkillTool())
        if self.registry.get("AskUserQuestion") is None:
            self.registry.add(AskUserQuestionTool())

        provider = build_provider(
            api_key=self.settings.effective_api_key(),
            base_url=self.settings.effective_base_url(),
        )
        engine = Engine(
            provider,
            self.registry,
            self.policy,
            system_prompt=self.build_system_prompt(self.skills),
            system_prompt_fn=lambda: self.build_system_prompt(self.skills),
            hooks=self._plugin_hooks(),
            ask_user=self.ask_user,
            compact_threshold=self.settings.auto_compact_tokens or None,
            cache=PromptCache(enabled=self.settings.prompt_cache),
            fallbacks=self._compatible_fallbacks(),
        )
        engine.state = self.state
        engine.state["skills"] = self.skills
        engine.state["mcp"] = self.mcp
        engine.state["memory"] = self.memory
        return engine

    def apply_settings(self, settings: Settings) -> None:
        self.settings = settings
        self.telemetry.enabled = settings.telemetry
        self.policy.mode = settings.permission_mode
        self.policy.rules = dict(settings.permission_rules)
        self.policy.engine = PolicyEngine(parse_rules(settings.policy_rules))
        self.policy.workspace = self.workspace
        self.policy.approvals.forget_all()
        self.engine = self._build_engine()

    def set_ask_user(self, handler: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        self.ask_user = handler
        self.engine.ask_user = handler

    def switch_workspace(self, raw: str) -> None:
        self.workspace = open_workspace(raw)
        self.policy.workspace = self.workspace
        self.memory = MemoryStore.for_workspace(self.workspace)
        self.settings.workspace = str(self.workspace)
        self.policy.approvals.forget_all()
        self.registry = default_registry()
        self._mcp_tool_names = []
        self._plugin_tool_names = []
        self.new_session()
        self.engine = self._build_engine()

    def refresh_system_prompt(self) -> None:
        self.engine.system_prompt = self.build_system_prompt(self.skills)

    def build_system_prompt(self, skills: dict[str, skill_store.Skill] | None = None) -> str:
        parts = [BASE_PROMPT.format(workspace=self.workspace)]
        memory_section = memory.build_section(self.workspace)
        if memory_section:
            parts.append(memory_section)
        skill_section = skill_store.prompt_section(skills or {})
        if skill_section:
            parts.append(skill_section)
        index = self.memory.index_markdown()
        if index:
            parts.append(index)
        return "\n\n---\n\n".join(parts)

    def grant_tool(
        self,
        tool_name: str,
        *,
        ttl: int | None = None,
        max_uses: int | None = None,
        reason: str = "用户永久允许",
    ) -> Any:
        return self.tokens.grant(
            ApprovalScope(policy=tool_name, action="invoke"),
            reason=reason,
            ttl=ttl,
            max_uses=max_uses,
        )

    def _run_worker_turn(self, worker: Any, prompt: str, cancel: Any) -> tuple[str, int, str]:
        """Worker runs are unattended: fresh session, no interactive approvals."""
        from codingagent.engine.events import DenyAll, NullSink

        session = Session.new(worker.cwd)
        session.title = f"[worker] {prompt.strip()[:30]}"
        summary = self.engine.run_turn(
            session,
            prompt,
            sink=NullSink(),
            approvals=DenyAll(),
            cancel=cancel,
            model=self.settings.resolved_model,
            max_tokens=self.settings.max_tokens,
            thinking=self.settings.thinking,
            effort=self.settings.effort,
        )
        self.store.save(session)
        output = ""
        for message in reversed(session.messages):
            if message.role == "assistant" and message.text().strip():
                output = message.text()
                break
        return summary.stop_reason, summary.usage.output_tokens, output

    def _run_cron_job(self, job: Any) -> str:
        """Scheduled runs are unattended: they get a fresh session and no approvals."""
        from codingagent.engine.events import DenyAll, NullSink

        session = Session.new(self.workspace)
        session.title = f"[定时] {job.name}"
        summary = self.engine.run_turn(
            session,
            job.prompt,
            sink=NullSink(),
            approvals=DenyAll(),
            model=self.settings.resolved_model,
            max_tokens=self.settings.max_tokens,
            thinking=self.settings.thinking,
            effort=self.settings.effort,
        )
        self.store.save(session)
        return f"{summary.stop_reason}，消息 {len(session.messages)} 条"

    def shutdown(self) -> None:
        workers = self.state.get("workers")
        if workers is not None:
            workers.stop_all()
        cron = self.state.get("cron")
        if cron is not None:
            cron.stop()
        lsp = self.state.get("lsp")
        if lsp is not None:
            lsp.close()
        close_ops_sessions()
        tasks = self.state.get("tasks")
        if tasks is not None:
            tasks.stop_all()
        if self.mcp is not None:
            self.mcp.close()
            self.mcp = None

    # -- sessions ----------------------------------------------------------

    def new_session(self) -> Session:
        self.session = Session.new(self.workspace)
        self.store.save(self.session)
        return self.session

    def fork_session(self, name: str | None = None, at: int | None = None) -> Session:
        forked = self.session.fork(name, at)
        self.session = forked
        self.store.save(forked)
        return forked

    def load_session(self, session_id: str) -> bool:
        loaded = self.store.load(self.workspace, session_id)
        if loaded is None:
            return False
        self.session = loaded
        return True

    def list_sessions(self) -> list[dict]:
        return self.store.list(self.workspace)

    def search_sessions(self, query: str) -> list[dict]:
        return self.store.search(self.workspace, query)

    def delete_session(self, session_id: str) -> None:
        self.store.delete(self.workspace, session_id)
        if session_id == self.session.id:
            self.new_session()

    def clear_sessions(self) -> int:
        """清空当前工作区的全部历史会话，并开启一个空白会话。"""
        removed = self.store.clear(self.workspace)
        self.new_session()
        return removed

    def rename_session(self, session_id: str, title: str) -> bool:
        renamed = self.store.rename(self.workspace, session_id, title)
        if renamed and session_id == self.session.id:
            self.session.title = title.strip() or self.session.title
        return renamed

    def export_session(self, session_id: str, target: Path) -> Path | None:
        session = self.session if session_id == self.session.id else self.store.load(
            self.workspace, session_id
        )
        if session is None:
            return None
        return self.store.export(session, target)

    def share_session(self, target: Path) -> Path:
        return self.store.share(self.session, target)

    def import_session(self, path: Path, title: str = "") -> Session:
        session = self.store.import_file(self.workspace, path)
        if title:
            session.title = title
            self.store.save(session)
        self.session = session
        return session

    def todos(self) -> list[dict[str, str]]:
        return list(self.state.get("todos") or [])

    def tasks(self) -> list[dict[str, Any]]:
        registry = self.state.get("tasks")
        if registry is None:
            return []
        return [task.summary() for task in registry.list()]

    def stop_task(self, task_id: str) -> bool:
        registry = self.state.get("tasks")
        return registry.stop(task_id, reason="用户终止") if registry else False

    def cron_jobs(self) -> list[dict[str, Any]]:
        registry = self.state.get("cron")
        if registry is None:
            return []
        return [
            {
                "id": job.id,
                "name": job.name,
                "interval": job.interval,
                "last_run": job.last_run,
                "last_status": job.last_status,
                "running": job.running,
            }
            for job in registry.list()
        ]

    def delete_cron(self, job_id: str) -> bool:
        registry = self.state.get("cron")
        return registry.delete(job_id) if registry else False

    def workers(self) -> list[dict[str, Any]]:
        registry = self.state.get("workers")
        if registry is None:
            return []
        return [worker.snapshot() for worker in registry.list()]

    def restart_worker(self, worker_id: str) -> bool:
        registry = self.state.get("workers")
        if registry is None:
            return False
        try:
            registry.restart(worker_id)
            return True
        except ValueError:
            return False

    def terminate_worker(self, worker_id: str) -> bool:
        registry = self.state.get("workers")
        if registry is None:
            return False
        try:
            registry.terminate(worker_id)
            return True
        except ValueError:
            return False

    def teams(self) -> list[dict[str, Any]]:
        registry = self.state.get("teams")
        if registry is None:
            return []
        return [team.snapshot() for team in registry.list()]

    @staticmethod
    def attach(path: str | Path) -> Block:
        from codingagent.app.attachments import attachment_block

        return attachment_block(path)

    def save(self) -> None:
        self.store.save(self.session)

    # -- turns -------------------------------------------------------------

    def send(
        self,
        text: str,
        *,
        sink: EventSink,
        approvals: ApprovalSink,
        cancel: threading.Event,
        attachments: list[Block] | None = None,
    ) -> TurnSummary:
        if not self.session.messages:
            self.session.title = text.strip()[:40] or "新会话"
        started = time.monotonic()
        self.telemetry.record(
            "turn_start",
            model=self.settings.resolved_model,
            workspace=str(self.workspace),
            messages=len(self.session.messages),
        )
        try:
            summary = self.engine.run_turn(
                self.session,
                text,
                sink=sink,
                approvals=approvals,
                cancel=cancel,
                model=self.settings.resolved_model,
                max_tokens=self.settings.max_tokens,
                thinking=self.settings.thinking,
                effort=self.settings.effort,
                attachments=attachments,
            )
        except Exception as exc:
            self.telemetry.record("turn_error", error=str(exc))
            raise
        self.session.usage.add(summary.usage)
        self.save()
        # Memory/skills can change mid-turn; keep the next request's prompt fresh.
        self.refresh_system_prompt()
        self.telemetry.record(
            "turn_end",
            duration_ms=int((time.monotonic() - started) * 1000),
            stop_reason=summary.stop_reason,
            iterations=summary.iterations,
            tool_calls=summary.tool_calls,
            interrupted=summary.interrupted,
            usage=summary.usage.as_dict(),
        )
        return summary


def workspace_from_settings(settings: Settings) -> Path:
    return open_workspace(settings.workspace)
