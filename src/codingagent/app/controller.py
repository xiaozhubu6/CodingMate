"""Application orchestration: settings + workspace + session + engine."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from codingagent.app import memory, plugins as plugin_store, skills as skill_store
from codingagent.app.ops import close_all as close_ops_sessions
from codingagent.app.ops.store import ConnectionStore
from codingagent.app.paths import mcp_config_path
from codingagent.app.settings import ModelProfile, Settings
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
- 需要了解代码时先用 Read / Glob / Grep / GitStatus，不要凭空猜测，也不要用 Bash 做同等检索。
- 修改文件用 Write / Edit；执行命令用 Bash。改完后自己跑相关验证。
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
        # False：内存占位会话，尚未落盘；打开空项目时不为用户自动建会话。
        self._session_persisted = False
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
        self._restore_workspace_session()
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
        engine.on_checkpoint = self._checkpoint_session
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

    # -- model profiles ----------------------------------------------------

    def active_profile(self) -> "ModelProfile | None":
        if not self.settings.active_profile_id:
            return None
        for profile in self.settings.model_profiles:
            if profile.id == self.settings.active_profile_id:
                return profile
        return None

    def list_model_profiles(self) -> list[dict]:
        return [p.redacted() for p in self.settings.model_profiles]

    def add_model_profile(self, data: dict) -> "ModelProfile":
        name = str(data.get("name") or "").strip()
        model = str(data.get("model") or "").strip()
        if not name:
            raise ValueError("档案名称不能为空")
        if not model:
            raise ValueError("模型名不能为空")
        profile = ModelProfile.new(
            name,
            model,
            base_url=str(data.get("base_url") or "").strip(),
            api_key=str(data.get("api_key") or ""),
            effort=str(data.get("effort") or "high"),
        )
        self.settings.model_profiles.append(profile)
        self.settings.save()
        return profile

    def update_model_profile(self, profile_id: str, data: dict) -> "ModelProfile | None":
        profile = next((p for p in self.settings.model_profiles if p.id == profile_id), None)
        if profile is None:
            return None
        if data.get("name") is not None and str(data["name"]).strip():
            profile.name = str(data["name"]).strip()
        if data.get("model") is not None and str(data["model"]).strip():
            profile.model = str(data["model"]).strip()
        if data.get("base_url") is not None:
            profile.base_url = str(data["base_url"]).strip()
        if data.get("effort") is not None:
            profile.effort = str(data["effort"])
        # 空 key 表示保持原值，避免表单回显空值覆盖凭据。
        if data.get("api_key"):
            profile.api_key = str(data["api_key"])
        self.settings.save()
        return profile

    def delete_model_profile(self, profile_id: str) -> bool:
        before = len(self.settings.model_profiles)
        self.settings.model_profiles = [
            p for p in self.settings.model_profiles if p.id != profile_id
        ]
        if len(self.settings.model_profiles) == before:
            return False
        if self.settings.active_profile_id == profile_id:
            self.settings.active_profile_id = ""
        self.settings.save()
        return True

    def activate_model_profile(self, profile_id: str) -> bool:
        if not any(p.id == profile_id for p in self.settings.model_profiles):
            return False
        profile = next(p for p in self.settings.model_profiles if p.id == profile_id)
        self.settings.active_profile_id = profile_id
        # 把档案内容同步到顶层生效字段，引擎装配逻辑保持单一来源。
        self.settings.model = profile.model
        self.settings.base_url = profile.base_url
        self.settings.api_key = profile.api_key
        self.settings.effort = profile.effort
        self.settings.save()
        self.apply_settings(self.settings)
        return True

    def set_ask_user(self, handler: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        self.ask_user = handler
        self.engine.ask_user = handler

    def switch_workspace(self, raw: str) -> None:
        self.workspace = open_workspace(raw)
        self.policy.workspace = self.workspace
        self.memory = MemoryStore.for_workspace(self.workspace)
        self.settings.workspace = str(self.workspace)
        self.settings.workspace_selected = True
        self.settings.save()
        self.policy.approvals.forget_all()
        self.registry = default_registry()
        self._mcp_tool_names = []
        self._plugin_tool_names = []
        self._restore_workspace_session()
        self.engine = self._build_engine()

    def close_workspace(self) -> None:
        """放下当前项目，回到未选择状态；目录本身保留。"""
        self.settings.workspace_selected = False
        self.settings.save()

    def refresh_system_prompt(self) -> None:
        self.engine.system_prompt = self.build_system_prompt(self.skills)

    # -- mcp servers ------------------------------------------------------

    def _global_mcp_path(self) -> Path:
        return mcp_config_path()

    def _read_mcp_config(self) -> dict:
        path = self._global_mcp_path()
        if not path.is_file():
            return {"servers": {}}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"mcp.json 解析失败：{exc}") from exc
        if not isinstance(data.get("servers"), dict):
            return {"servers": {}}
        return data

    def _write_mcp_config(self, data: dict) -> None:
        path = self._global_mcp_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(".mcp.json.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, ensure_ascii=False)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    def list_mcp_servers(self, *, probe: bool = False) -> dict:
        """列出 MCP。默认只读缓存状态；probe=True 时才对每个服务发 ping。"""
        config = self._read_mcp_config()
        if self.mcp is None:
            health: dict = {}
        elif probe:
            health = self.mcp.healthcheck()
        else:
            health = self.mcp.cached_health()
        servers = []
        for name, raw in config["servers"].items():
            state = health.get(name, {}).get("status", "not_loaded")
            servers.append(
                {
                    "name": name,
                    "transport": "http" if raw.get("url") else "stdio",
                    "url": raw.get("url", ""),
                    "command": raw.get("command", ""),
                    "args": raw.get("args", []),
                    "status": state,
                }
            )
        return {"servers": servers, "problems": list(self.mcp_errors)}

    def add_mcp_server(self, name: str, raw: dict) -> dict:
        from codingagent.engine.mcp_client import validate_server_config

        name = name.strip()
        config, problems = validate_server_config(name, raw)
        if config is None:
            raise ValueError("；".join(problems) or "MCP 配置无效")
        data = self._read_mcp_config()
        if name in data["servers"]:
            raise ValueError(f"MCP 服务器「{name}」已存在")
        data["servers"][name] = raw
        self._write_mcp_config(data)
        self._reload_mcp()
        return {"name": name, "problems": problems}

    def delete_mcp_server(self, name: str) -> bool:
        data = self._read_mcp_config()
        if name not in data["servers"]:
            return False
        data["servers"].pop(name)
        self._write_mcp_config(data)
        self._reload_mcp()
        return True

    def restart_mcp_server(self, name: str) -> dict:
        if self.mcp is None:
            raise ValueError("没有已加载的 MCP 服务器")
        return self.mcp.restart(name)

    def _reload_mcp(self) -> None:
        # 强制签名失效后重建，使新配置生效并刷新注册表里的 MCP 工具。
        self._mcp_signature = ""
        self._start_mcp()

    # -- skills -----------------------------------------------------------

    def list_skills(self) -> list[dict]:
        return [
            {"name": s.name, "description": s.description, "path": str(s.path)}
            for s in sorted(self.skills.values(), key=lambda x: x.name)
        ]

    def get_skill(self, name: str) -> dict | None:
        skill = self.skills.get(name)
        if skill is None:
            return None
        return {"name": skill.name, "description": skill.description, "body": skill.body, "path": str(skill.path)}

    def install_skill(self, source: str) -> dict:
        skill = skill_store.install(source)
        self.apply_settings(self.settings)  # 重新发现技能并重建引擎
        return {"name": skill.name, "description": skill.description}

    def uninstall_skill(self, name: str) -> bool:
        if name not in self.skills:
            return False
        skill_store.uninstall(name)
        self.apply_settings(self.settings)
        return True

    # -- compaction -------------------------------------------------------

    def session_tokens(self) -> int:
        from codingagent.engine.compaction import estimate_tokens

        return estimate_tokens(self.session)

    def session_token_stats(self) -> dict:
        """上下文估算 + 会话累计用量，供界面常显。"""
        usage = self.session.usage
        return {
            "tokens": self.session_tokens(),
            "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
            "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
        }

    def usage_stats(self) -> dict:
        """本机全部会话的累计 token 用量。"""
        from codingagent.models import Usage

        total = Usage()
        seen_current = False
        for meta in self.store.list_all_meta():
            if meta.get("id") == self.session.id:
                total.add(self.session.usage)
                seen_current = True
                continue
            raw = meta.get("usage") or {}
            total.add(
                Usage(
                    input_tokens=int(raw.get("input_tokens", 0) or 0),
                    output_tokens=int(raw.get("output_tokens", 0) or 0),
                    cache_read_input_tokens=int(raw.get("cache_read_input_tokens", 0) or 0),
                    cache_creation_input_tokens=int(
                        raw.get("cache_creation_input_tokens", 0) or 0
                    ),
                )
            )
        if not seen_current:
            total.add(self.session.usage)
        return {
            "total": {
                "input_tokens": total.input_tokens,
                "output_tokens": total.output_tokens,
                "total_tokens": total.input_tokens + total.output_tokens,
            }
        }

    def compact_session(self, *, force: bool = False) -> dict:
        """压缩当前会话：先裁旧工具输出；手动触发或超阈值时再用模型摘要。"""
        from codingagent.engine.compaction import (
            compact_with_model,
            estimate_tokens,
            trim_old_tool_results,
        )

        before = estimate_tokens(self.session)
        trimmed = trim_old_tool_results(self.session)
        summarized = False
        threshold = self.settings.auto_compact_tokens or 150_000
        # 用户点「压缩」视为显式要求：只要还有可摘要的历史就走模型摘要。
        if force or estimate_tokens(self.session) > threshold:
            summarized = compact_with_model(
                self.engine.provider,
                self.session,
                model=self.settings.resolved_model,
                max_tokens=min(self.settings.max_tokens, 8000),
            )
        self.store.save(self.session)
        after = estimate_tokens(self.session)
        return {
            "ok": True,
            "before_tokens": before,
            "after_tokens": after,
            "trimmed_tool_results": trimmed,
            "summarized": summarized,
            "unchanged": after >= before and not trimmed and not summarized,
        }

    def _checkpoint_session(self, session: Session) -> None:
        if session.id == self.session.id and self._session_persisted:
            self.store.save(session)

    def build_system_prompt(self, skills: dict[str, skill_store.Skill] | None = None) -> str:
        parts = [BASE_PROMPT.format(workspace=self.workspace)]
        from codingagent.app import git_ops

        git_section = git_ops.prompt_section(self.workspace)
        if git_section:
            parts.append(git_section)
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

    def _empty_session(self) -> Session:
        """内存占位：不落盘，侧栏也不显示。"""
        self.session = Session.new(self.workspace)
        self._session_persisted = False
        return self.session

    def _restore_workspace_session(self) -> None:
        """有历史则打开最近一条；没有则保持空，不自动创建。"""
        existing = self.store.list(self.workspace)
        if not existing:
            self._empty_session()
            return
        if self.load_session(str(existing[0]["id"])):
            return
        self._empty_session()

    def ensure_session(self) -> Session:
        """首条消息发送前：若仍是占位会话则落盘，使其出现在会话列表。"""
        if not self._session_persisted:
            self.store.save(self.session)
            self._session_persisted = True
        return self.session

    def new_session(self) -> Session:
        self.session = Session.new(self.workspace)
        self.store.save(self.session)
        self._session_persisted = True
        return self.session

    def fork_session(self, name: str | None = None, at: int | None = None) -> Session:
        forked = self.session.fork(name, at)
        self.session = forked
        self.store.save(forked)
        self._session_persisted = True
        return forked

    def load_session(self, session_id: str) -> bool:
        loaded = self.store.load(self.workspace, session_id)
        if loaded is None:
            return False
        self.session = loaded
        self._session_persisted = True
        return True

    def list_sessions(self) -> list[dict]:
        return self.store.list(self.workspace)

    def list_sessions_for(self, workspace: str | Path) -> list[dict]:
        """列出任意已登记工作区的会话（不切换当前作用域）。"""
        path = Path(workspace).expanduser()
        if not path.is_dir():
            raise ValueError("目录不存在")
        return self.store.list(path.resolve())

    def search_sessions(self, query: str) -> list[dict]:
        return self.store.search(self.workspace, query)

    def delete_session(self, session_id: str) -> None:
        self.store.delete(self.workspace, session_id)
        if session_id == self.session.id:
            self._restore_workspace_session()

    def clear_sessions(self) -> int:
        """清空当前工作区的全部历史会话，回到无会话状态。"""
        removed = self.store.clear(self.workspace)
        self._empty_session()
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
        if not self.settings.workspace_selected:
            raise RuntimeError("请先选择项目文件夹")
        if not self.settings.effective_api_key():
            raise RuntimeError("请先配置模型")
        self.ensure_session()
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
