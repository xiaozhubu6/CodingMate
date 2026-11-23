"""Slash commands handled locally by the application layer."""

from __future__ import annotations

from dataclasses import dataclass

from codingagent.app import memory, plugins as plugin_store
from codingagent.engine.compaction import estimate_tokens, trim_old_tool_results
import time


@dataclass
class CommandResult:
    text: str = ""
    action: str | None = None  # clear | new | quit
    ok: bool = True


HELP = """可用命令：
/help                      显示帮助
/status                    工作区、模型、权限模式
/new                       新建会话
/clear                     清空当前会话（UI）
/compact                   裁剪较早的工具输出
/cost                      本会话 token 用量
/context                   上下文占用估算
/memory                    列出项目记忆文件
/init                      在当前目录创建 CLAUDE.md
/diff                      查看 git 改动
/commit <message>          暂存全部改动并提交
/branch [list|new <name>|switch <name>]
/pr [draft|create <title>] 生成 PR 草稿或创建 PR
/issue [n]                 列出 issue（需要 gh）
/files                     查看工作区改动文件
/doctor                    环境检查
/model [alias|id]          查看或切换模型
/effort [level]            查看或切换推理强度
/permissions [list|allow|deny|ask|reset <tool>]
/permissions [rule <tool> <allow|deny|ask>|grant <tool> [ttl] [max_uses]|tokens]
/config                    查看当前配置
/sessions                  列出会话
/fork [name]               从当前会话复制出一个分支
/rewind <n>                保留前 n 条消息，分支出一个新会话
/resume <id|latest>        恢复会话
/rename <title>            重命名当前会话
/export [path]             导出当前会话为 Markdown
/share [path]              导出可移植共享包（.jsonl）
/import <path>             导入共享包为新会话
/history [n]               最近 n 条消息
/skills [list|show <name>|install <dir>|uninstall <name>]
/plugin [list|enable <name>|disable <name>]
/mcp                       查看 MCP 服务器健康状态（/mcp restart <名> 重启）
/hooks                     查看已配置的 hooks
/quit                      退出

预留（尚未实现）：/plan"""

RESERVED = ("/plan",)


class CommandRegistry:
    def __init__(self, controller):
        self.controller = controller

    @property
    def workspace(self):
        return self.controller.workspace

    @property
    def settings(self):
        return self.controller.settings

    @property
    def session(self):
        return self.controller.session

    def names(self) -> list[str]:
        return [
            "/help",
            "/status",
            "/new",
            "/clear",
            "/compact",
            "/cost",
            "/context",
            "/memory",
            "/init",
            "/diff",
            "/commit",
            "/branch",
            "/pr",
            "/issue",
            "/files",
            "/doctor",
            "/model",
            "/effort",
            "/permissions",
            "/config",
            "/sessions",
            "/fork",
            "/rewind",
            "/resume",
            "/rename",
            "/export",
            "/history",
            "/skills",
            "/plugin",
            "/mcp",
            "/hooks",
            "/quit",
        ]

    def run(self, line: str) -> CommandResult | None:
        if not line.startswith("/"):
            return None
        name, _, arg = line.strip().partition(" ")
        plugin_command = self.controller.plugin_commands().get(name)
        if plugin_command is not None:
            template = str(plugin_command.get("prompt") or "")
            return CommandResult(
                text=template.replace("$ARGUMENTS", arg.strip()),
                action="prompt",
            )
        if name in RESERVED:
            return CommandResult(f"{name} 尚未实现", ok=False)
        handler = {
            "/help": self._help,
            "/status": self._status,
            "/new": self._new,
            "/clear": self._clear,
            "/compact": self._compact,
            "/cost": self._cost,
            "/context": self._context,
            "/memory": self._memory,
            "/init": self._init,
            "/diff": self._diff,
            "/commit": self._commit,
            "/branch": self._branch,
            "/pr": self._pr,
            "/issue": self._issue,
            "/files": self._files,
            "/doctor": self._doctor,
            "/model": self._model,
            "/effort": self._effort,
            "/permissions": self._permissions,
            "/config": self._config,
            "/sessions": self._sessions,
            "/fork": self._fork,
            "/rewind": self._rewind,
            "/resume": self._resume,
            "/rename": self._rename,
            "/export": self._export,
            "/share": self._share,
            "/import": self._import,
            "/history": self._history,
            "/skills": self._skills,
            "/plugin": self._plugin,
            "/mcp": self._mcp,
            "/hooks": self._hooks,
            "/quit": self._quit,
        }.get(name)
        if handler is None:
            return CommandResult(f"未知命令：{name}", ok=False)
        return handler(arg.strip())

    # -- handlers ----------------------------------------------------------

    def _help(self, _: str) -> CommandResult:
        return CommandResult(HELP)

    def _status(self, _: str) -> CommandResult:
        return CommandResult(
            "\n".join(
                [
                    f"工作区：{self.workspace}",
                    f"模型：{self.settings.resolved_model}",
                    f"权限：{self.settings.permission_mode}",
                    f"消息数：{len(self.session.messages)}",
                    f"约 {estimate_tokens(self.session)} tokens",
                    f"技能：{len(self.controller.skills)}",
                    f"MCP 服务器：{len(self.controller.mcp.servers) if self.controller.mcp else 0}",
                ]
            )
        )

    def _new(self, _: str) -> CommandResult:
        return CommandResult("已新建会话", action="new")

    def _clear(self, _: str) -> CommandResult:
        return CommandResult("已清空当前会话", action="clear")

    def _compact(self, _: str) -> CommandResult:
        changed = trim_old_tool_results(self.session)
        return CommandResult(f"已裁剪 {changed} 条较早的工具输出")

    def _cost(self, _: str) -> CommandResult:
        from codingagent.app.costs import format_cost

        usage = self.session.usage
        return CommandResult(
            f"输入 {usage.input_tokens} / 输出 {usage.output_tokens} / "
            f"缓存读 {usage.cache_read_input_tokens} / "
            f"缓存写 {usage.cache_creation_input_tokens}\n"
            + format_cost(self.settings.resolved_model, usage)
        )

    def _memory(self, _: str) -> CommandResult:
        files = memory.discover(self.workspace)
        if not files:
            return CommandResult("没有找到 CLAUDE.md / CLAW.md / AGENTS.md")
        return CommandResult("\n".join(str(p) for p in files))

    def _init(self, _: str) -> CommandResult:
        target = self.workspace / "CLAUDE.md"
        if target.exists():
            return CommandResult("CLAUDE.md 已存在", ok=False)
        target.write_text(
            "# 项目说明\n\n在这里写下这个项目的结构、约定和常用命令。\n",
            encoding="utf-8",
        )
        return CommandResult(f"已创建 {target}")

    def _diff(self, _: str) -> CommandResult:
        from codingagent.app.git_ops import git_diff

        return CommandResult(git_diff(self.workspace))

    def _doctor(self, _: str) -> CommandResult:
        from codingagent.app.diagnostics import doctor

        return CommandResult(doctor(self.settings, self.workspace))

    def _context(self, _: str) -> CommandResult:
        from codingagent.providers.preflight import (
            context_window,
            estimate_request_tokens,
        )

        estimated = estimate_request_tokens(
            self.controller.engine.system_prompt,
            self.session.messages,
            self.controller.registry.specs(),
        )
        window = context_window(self.settings.resolved_model)
        return CommandResult(
            f"消息 {len(self.session.messages)} 条\n"
            f"估算 {estimated} tokens\n"
            f"模型窗口 {window}，预留输出 {self.settings.max_tokens}\n"
            f"自动压缩阈值 {self.settings.auto_compact_tokens}"
        )

    def _commit(self, arg: str) -> CommandResult:
        if not arg:
            return CommandResult("用法：/commit <提交说明>", ok=False)
        from codingagent.app.git_ops import git_commit

        return CommandResult(git_commit(self.workspace, arg))

    def _branch(self, arg: str) -> CommandResult:
        from codingagent.app.git_ops import create_branch, list_branches, switch_branch

        parts = arg.split()
        action = parts[0] if parts else "list"
        target = parts[1] if len(parts) > 1 else ""
        if action == "list":
            return CommandResult(list_branches(self.workspace))
        if action == "new":
            if not target:
                return CommandResult("用法：/branch new <name>", ok=False)
            output = create_branch(self.workspace, target)
            return CommandResult(output, ok="失败" not in output and "非法" not in output)
        if action == "switch":
            if not target:
                return CommandResult("用法：/branch switch <name>", ok=False)
            output = switch_branch(self.workspace, target)
            return CommandResult(output, ok="失败" not in output and "非法" not in output)
        return CommandResult("用法：/branch [list|new <name>|switch <name>]", ok=False)

    def _pr(self, arg: str) -> CommandResult:
        from codingagent.app.git_ops import create_pr, pr_draft

        parts = arg.split(maxsplit=1)
        action = parts[0] if parts else "draft"
        rest = parts[1] if len(parts) > 1 else ""
        if action == "draft":
            return CommandResult(pr_draft(self.workspace, rest))
        if action == "create":
            if not rest:
                return CommandResult("用法：/pr create <标题>", ok=False)
            return CommandResult(create_pr(self.workspace, rest))
        return CommandResult("用法：/pr [draft [base] | create <标题>]", ok=False)

    def _issue(self, arg: str) -> CommandResult:
        from codingagent.app.git_ops import list_issues

        try:
            limit = int(arg) if arg else 10
        except ValueError:
            return CommandResult("用法：/issue [数量]", ok=False)
        return CommandResult(list_issues(self.workspace, limit))

    def _files(self, _: str) -> CommandResult:
        from codingagent.app.git_ops import git_status
        from codingagent.app.workspace import is_git_repo

        if is_git_repo(self.workspace):
            return CommandResult(git_status(self.workspace))
        files = [
            str(path.relative_to(self.workspace))
            for path in sorted(self.workspace.rglob("*"))
            if path.is_file()
            and ".git" not in path.parts
            and ".venv" not in path.parts
            and "node_modules" not in path.parts
        ][:100]
        return CommandResult("\n".join(files) or "工作区没有文件")

    def _model(self, arg: str) -> CommandResult:
        if not arg:
            return CommandResult(
                f"当前模型：{self.settings.model}\n用法：/model <模型名>"
            )
        name = arg.strip()
        self.settings.model = name
        self.settings.save()
        self.controller.apply_settings(self.settings)
        return CommandResult(f"已切换到 {name}")

    def _effort(self, arg: str) -> CommandResult:
        levels = ("low", "medium", "high", "xhigh", "max")
        if not arg:
            return CommandResult(f"当前推理强度：{self.settings.effort}")
        if arg not in levels:
            return CommandResult(f"可选：{', '.join(levels)}", ok=False)
        self.settings.effort = arg
        self.settings.save()
        return CommandResult(f"推理强度已设为 {arg}")

    def _permissions(self, arg: str) -> CommandResult:
        parts = arg.split()
        action = parts[0] if parts else "list"
        target = parts[1] if len(parts) > 1 else ""

        if action == "list":
            rules = self.settings.permission_rules
            lines = [f"模式：{self.settings.permission_mode}"]
            if rules:
                lines.append("工具规则：")
                lines.extend(f"  {tool} → {rule}" for tool, rule in sorted(rules.items()))
            else:
                lines.append("没有工具规则")
            if self.settings.policy_rules:
                lines.append("策略规则：")
                for rule in self.settings.policy_rules:
                    lines.append(
                        f"  {rule.get('name') or rule.get('tool')} · {rule.get('tool', '*')}"
                        f" → {rule.get('action')} (priority {rule.get('priority', 0)})"
                    )
            grants = self.controller.tokens.list_active()
            lines.append(f"有效审批令牌：{len(grants)}")
            return CommandResult("\n".join(lines))
        if action == "tokens":
            grants = self.controller.tokens.list_active()
            if not grants:
                return CommandResult("没有有效审批令牌")
            return CommandResult(
                "\n".join(
                    f"{grant.token[:8]} · {grant.scope.policy} → {grant.scope.action}"
                    f" · 已用 {grant.uses}"
                    + (f"/{grant.max_uses}" if grant.max_uses else "")
                    for grant in grants
                )
            )
        if action == "grant":
            if not target:
                return CommandResult("用法：/permissions grant <tool> [ttl_seconds] [max_uses]", ok=False)
            name = self.controller.registry.names()
            matched = next((n for n in name if n.lower() == target.lower()), None)
            if matched is None:
                return CommandResult(f"未知工具：{target}", ok=False)
            ttl = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None
            max_uses = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else None
            grant = self.controller.grant_tool(matched, ttl=ttl, max_uses=max_uses)
            return CommandResult(f"已签发审批令牌 {grant.token[:8]} 给 {matched}")
        if action == "rule":
            if len(parts) < 3:
                return CommandResult("用法：/permissions rule <tool> <allow|deny|ask> [priority]", ok=False)
            rule_action = parts[2]
            if rule_action not in ("allow", "deny", "ask"):
                return CommandResult("动作必须是 allow/deny/ask", ok=False)
            priority = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
            self.settings.policy_rules.append(
                {
                    "name": f"{target}-{rule_action}",
                    "tool": target,
                    "action": rule_action,
                    "priority": priority,
                }
            )
            self.settings.save()
            self.controller.apply_settings(self.settings)
            return CommandResult(f"已添加策略规则：{target} → {rule_action}")
        if action == "reset":
            self.settings.permission_rules = {}
            self.settings.save()
            self.controller.apply_settings(self.settings)
            return CommandResult("已清空权限规则")
        if action not in ("allow", "deny", "ask"):
            return CommandResult(
                "用法：/permissions [list|allow|deny|ask|reset <tool>|rule|grant|tokens]",
                ok=False,
            )
        if not target:
            return CommandResult(f"用法：/permissions {action} <tool>", ok=False)
        name = self.controller.registry.names()
        matched = next((n for n in name if n.lower() == target.lower()), None)
        if matched is None:
            return CommandResult(f"未知工具：{target}。可用：{', '.join(name)}", ok=False)
        self.settings.permission_rules[matched] = action
        self.settings.save()
        self.controller.apply_settings(self.settings)
        return CommandResult(f"{matched} 规则已设为 {action}")

    def _config(self, _: str) -> CommandResult:
        from codingagent.security.redact import redact

        key = self.settings.api_key
        lines = [
            f"model: {self.settings.model}",
            f"base_url: {self.settings.base_url or '（默认）'}",
            f"api_key: {'（已设置）' if key else '（未设置，使用环境变量）'}",
            f"permission_mode: {self.settings.permission_mode}",
            f"effort: {self.settings.effort}",
            f"thinking: {self.settings.thinking}",
            f"max_tokens: {self.settings.max_tokens}",
            f"auto_compact_tokens: {self.settings.auto_compact_tokens}",
            f"sandbox: {self.settings.sandbox}",
            f"telemetry: {self.settings.telemetry}",
            f"enabled_plugins: {', '.join(self.settings.enabled_plugins) or '（无）'}",
            f"policy_rules: {len(self.settings.policy_rules)}",
            f"prompt_cache: {self.settings.prompt_cache}",
            f"fallback_models: {', '.join(self.settings.fallback_models) or '（无）'}",
            f"workspace: {self.workspace}",
        ]
        return CommandResult(redact("\n".join(lines)))

    def _sessions(self, _: str) -> CommandResult:
        sessions = self.controller.store.list(self.workspace)
        if not sessions:
            return CommandResult("没有会话")
        lines = [
            f"{meta.get('id')} · {meta.get('title')} · "
            f"{time.strftime('%m-%d %H:%M', time.localtime(meta.get('created_at', 0)))}"
            for meta in sessions
        ]
        return CommandResult("\n".join(lines))

    def _fork(self, arg: str) -> CommandResult:
        forked = self.controller.fork_session(arg.strip() or None)
        return CommandResult(f"已分支到会话 {forked.id}", action="reload")

    def _rewind(self, arg: str) -> CommandResult:
        if not arg.strip():
            return CommandResult("用法：/rewind <保留的消息条数>", ok=False)
        try:
            count = int(arg)
        except ValueError:
            return CommandResult("用法：/rewind <保留的消息条数>", ok=False)
        if count < 0:
            return CommandResult("条数不能为负", ok=False)
        forked = self.controller.fork_session("rewind", at=count)
        return CommandResult(
            f"已回退到前 {count} 条消息，新会话 {forked.id}", action="reload"
        )

    def _resume(self, arg: str) -> CommandResult:
        if not arg:
            return CommandResult("用法：/resume <会话 id | latest>", ok=False)
        session_id = arg
        if arg == "latest":
            sessions = self.controller.store.list(self.workspace)
            if not sessions:
                return CommandResult("没有可恢复的会话", ok=False)
            session_id = sessions[0]["id"]
        if not self.controller.load_session(session_id):
            return CommandResult(f"会话不存在：{session_id}", ok=False)
        return CommandResult(f"已恢复会话 {session_id}", action="reload")

    def _rename(self, arg: str) -> CommandResult:
        if not arg:
            return CommandResult("用法：/rename <标题>", ok=False)
        self.controller.store.rename(self.workspace, self.session.id, arg)
        self.session.title = arg.strip()
        return CommandResult("已重命名", action="reload")

    def _export(self, arg: str) -> CommandResult:
        from codingagent.security.path_scope import PathEscape, resolve_in_workspace

        target_name = arg or f"session-{self.session.id}.md"
        try:
            target = resolve_in_workspace(self.workspace, target_name)
        except PathEscape as exc:
            return CommandResult(str(exc), ok=False)
        path = self.controller.store.export(self.session, target)
        return CommandResult(f"已导出到 {path}")

    def _share(self, arg: str) -> CommandResult:
        from codingagent.security.path_scope import PathEscape, resolve_in_workspace

        target_name = arg or f"session-{self.session.id}.jsonl"
        try:
            target = resolve_in_workspace(self.workspace, target_name)
        except PathEscape as exc:
            return CommandResult(str(exc), ok=False)
        path = self.controller.share_session(target)
        return CommandResult(f"共享包已写出：{path}（用 /import 在其他工作区导入）")

    def _import(self, arg: str) -> CommandResult:
        from codingagent.security.path_scope import PathEscape, resolve_in_workspace

        if not arg:
            return CommandResult("用法：/import <共享包 .jsonl 路径>", ok=False)
        try:
            source = resolve_in_workspace(self.workspace, arg)
        except PathEscape as exc:
            return CommandResult(str(exc), ok=False)
        if not source.is_file():
            return CommandResult(f"文件不存在：{arg}", ok=False)
        try:
            session = self.controller.import_session(source)
        except (OSError, ValueError) as exc:
            return CommandResult(f"导入失败：{exc}", ok=False)
        return CommandResult(f"已导入会话 {session.id}：{session.title}")

    def _history(self, arg: str) -> CommandResult:
        try:
            limit = int(arg) if arg else 10
        except ValueError:
            return CommandResult("用法：/history [条数]", ok=False)
        lines = []
        for message in self.session.messages[-limit:]:
            if message.role == "user":
                text = message.text().strip() or "[工具结果]"
                lines.append(f"用户：{text[:100]}")
            else:
                tools = [b.name for b in message.blocks if b.type == "tool_use"]
                text = message.text().strip()
                if text:
                    lines.append(f"助手：{text[:100]}")
                if tools:
                    lines.append(f"  ↳ 调用 {', '.join(tools)}")
        return CommandResult("\n".join(lines) or "没有历史")

    def _skills(self, arg: str) -> CommandResult:
        skills = self.controller.skills
        parts = arg.split(maxsplit=1)
        action = parts[0] if parts else "list"
        rest = parts[1].strip() if len(parts) > 1 else ""

        if action == "install":
            if not rest:
                return CommandResult("用法：/skills install <目录>", ok=False)
            from codingagent.app.skills import SkillInstallError, install

            try:
                skill = install(rest)
            except SkillInstallError as exc:
                return CommandResult(str(exc), ok=False)
            self.controller.apply_settings(self.settings)
            return CommandResult(f"已安装技能 {skill.name}")
        if action == "uninstall":
            if not rest:
                return CommandResult("用法：/skills uninstall <name>", ok=False)
            from codingagent.app.skills import SkillInstallError, uninstall

            try:
                uninstall(rest)
            except SkillInstallError as exc:
                return CommandResult(str(exc), ok=False)
            self.controller.apply_settings(self.settings)
            return CommandResult(f"已卸载技能 {rest}")

        if action in ("list", ""):
            if not skills:
                return CommandResult(
                    "没有技能。放到 ~/.codingagent/skills/<name>/SKILL.md 或 "
                    "<工作区>/.codingagent/skills/<name>/SKILL.md"
                )
            return CommandResult(
                "\n".join(
                    f"{name} — {skills[name].description}" for name in sorted(skills)
                )
            )
        if action == "show":
            skill = skills.get(rest)
            if skill is None:
                return CommandResult(f"未知技能：{rest}", ok=False)
            return CommandResult(f"# {skill.name}\n{skill.path}\n\n{skill.body}")
        return CommandResult("用法：/skills [list|show <name>|install <dir>|uninstall <name>]", ok=False)

    def _plugin(self, arg: str) -> CommandResult:
        parts = arg.split()
        action = parts[0] if parts else "list"
        target = parts[1] if len(parts) > 1 else ""
        plugins = plugin_store.discover()
        enabled = self.settings.enabled_plugins

        if action == "list":
            return CommandResult("\n".join(plugin_store.list_lines(plugins, enabled)))
        if action in ("enable", "disable"):
            if not target:
                return CommandResult(f"用法：/plugin {action} <name>", ok=False)
            if not any(p.name == target for p in plugins):
                return CommandResult(f"未知插件：{target}", ok=False)
            if action == "enable" and target not in enabled:
                enabled.append(target)
            if action == "disable" and target in enabled:
                enabled.remove(target)
            self.settings.save()
            self.controller.apply_settings(self.settings)
            return CommandResult(f"已{'启用' if action == 'enable' else '禁用'}插件 {target}")
        if action == "install":
            if not target:
                return CommandResult("用法：/plugin install <本地目录或 git 地址>", ok=False)
            try:
                plugin = plugin_store.install(target)
            except ValueError as exc:
                return CommandResult(f"安装失败：{exc}", ok=False)
            self.controller.apply_settings(self.settings)
            return CommandResult(f"已安装插件 {plugin.name}，用 /plugin enable {plugin.name} 启用")
        if action == "uninstall":
            if not target:
                return CommandResult("用法：/plugin uninstall <name>", ok=False)
            try:
                removed = plugin_store.uninstall(target)
            except ValueError as exc:
                return CommandResult(str(exc), ok=False)
            if not removed:
                return CommandResult(f"插件不存在：{target}", ok=False)
            if target in enabled:
                enabled.remove(target)
                self.settings.save()
            self.controller.apply_settings(self.settings)
            return CommandResult(f"已卸载插件 {target}")
        return CommandResult(f"未知操作：{action}", ok=False)

    def _mcp(self, arg: str) -> CommandResult:
        manager = self.controller.mcp
        parts = arg.split(None, 1)
        action = parts[0] if parts else ""
        target = parts[1] if len(parts) > 1 else ""
        if action == "restart":
            if manager is None or not target:
                return CommandResult("用法：/mcp restart <服务器名>", ok=False)
            report = manager.restart(target)
            return CommandResult(
                f"{target}: {report.get('status')} — {report.get('detail', '')}",
                ok=report.get("status") == "healthy",
            )
        lines: list[str] = []
        if manager is None:
            lines.append("没有 MCP 服务器。配置写到 ~/.codingagent/mcp.json 或 <工作区>/.codingagent/mcp.json")
        else:
            health = manager.healthcheck()
            for name in sorted(manager.servers):
                state = health.get(name, {}).get("status", "unknown")
                lines.append(f"[{state}] {name}")
            if not manager.servers:
                lines.append("没有成功连接的 MCP 服务器")
        for problem in self.controller.mcp_errors:
            lines.append(f"[问题] {problem}")
        return CommandResult("\n".join(lines))

    def _hooks(self, _: str) -> CommandResult:
        hooks = getattr(self.controller.engine, "hooks", None)
        entries = getattr(hooks, "entries", None)
        if not entries:
            return CommandResult(
                "没有 hooks。配置写到 ~/.codingagent/hooks.json 或 "
                "<工作区>/.codingagent/hooks.json"
            )
        return CommandResult(
            "\n".join(
                f"{entry.event} · {entry.matcher or '*'} · {entry.command}"
                for entry in entries
            )
        )

    def _quit(self, _: str) -> CommandResult:
        return CommandResult("", action="quit")
