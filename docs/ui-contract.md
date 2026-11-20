# 前后端接口契约

前端只依赖本文件列出的接口；后端不修改 `src/codingagent/ui/`。

## AgentController

`from codingagent.app.controller import AgentController`

| 成员 | 说明 |
|---|---|
| `workspace: Path` | 当前工作区 |
| `settings: Settings` | 当前配置 |
| `session: Session` | 当前会话 |
| `engine: Engine` | 当前引擎（只读使用） |
| `registry: ToolRegistry` | 已注册工具 |
| `skills: dict[str, Skill]` | 已发现技能 |
| `mcp` / `mcp_errors` | MCP 管理器与错误 |
| `send(text, sink=, approvals=, cancel=, attachments=)` | 跑一轮；`attachments: list[Block]` |
| `new_session()` | 新建会话并落盘 |
| `load_session(id) -> bool` | 恢复会话 |
| `list_sessions() -> list[dict]` | 当前工作区会话 |
| `search_sessions(query) -> list[dict]` | 标题/正文搜索，`match` 字段是命中片段 |
| `delete_session(id)` | 删除；若删的是当前会话会自动新建 |
| `rename_session(id, title) -> bool` | |
| `fork_session(name=None, at=None) -> Session` | 分支/回退：`at` 是保留的消息条数 |
| `grant_tool(tool, ttl=None, max_uses=None)` | 签发持久审批令牌 |
| `tokens.list_active()` | 当前有效令牌 |
| `memory` | `MemoryStore`，可读 `index_markdown()` |
| `export_session(id, target: Path) -> Path \\| None` | 导出 Markdown |
| `todos() -> list[dict]` | TodoWrite 的当前清单 |
| `tasks() -> list[dict]` | 后台任务摘要（id/command/status/exit_code/时间） |
| `stop_task(id) -> bool` | 终止后台任务 |
| `cron_jobs() -> list[dict]` | 定时任务（id/name/interval/last_run/last_status） |
| `delete_cron(id) -> bool` | 删除定时任务 |
| `workers() -> list[dict]` | Worker 快照（状态/信任/attempts/错误） |
| `restart_worker(id)` / `terminate_worker(id)` | |
| `teams() -> list[dict]` | Team 编组 |
| `attach(path) -> Block` | 生成图片/PDF 附件块，失败抛 `AttachmentError` |
| `set_ask_user(handler)` | 注册结构化提问处理器 |
| `apply_settings(settings)` | 应用设置并重建引擎 |
| `switch_workspace(raw)` | 切换工作区并新建会话 |
| `shutdown()` | 关闭 MCP 等资源 |

## EventSink（引擎 → 界面）

```python
text(chunk: str)
thinking(chunk: str)
tool_start(call: ToolCall)
tool_result(call: ToolCall, output: str, is_error: bool)
usage(usage: Usage)
notice(text: str)
turn_end(summary: TurnSummary)
```

回调来自后台线程；界面更新需要线程安全。

## ApprovalSink（权限审批）

```python
request(call: ToolCall, reason: str) -> "once" | "session" | "always" | "deny"
```

`session` 表示本会话同类工具后续自动允许；`always` 同时写入持久审批令牌。
超时应返回 `deny`。

## ask_user 处理器

入参：

```python
{"questions": [{"question": str, "header": str, "options": [{"label": str, "description": str}]}]}
```

返回 `{question: answer}`。引擎把它接到 `AskUserQuestion` 工具。

## 附件

```python
from codingagent.app.attachments import attachment_block, build_attachments

block = attachment_block("/path/a.png")        # Block(type="image", media_path=..., media_type=...)
blocks, errors = build_attachments([p1, p2])   # 批量，错误不抛出
```

支持：png / jpg / jpeg / gif / webp / pdf，单文件上限 20MB。
附件按路径存储，请求时才编码，所以会话文件不会暴涨。

发送：`controller.send(..., attachments=[block])`。
界面展示：用户消息里的 `image` / `document` 块只显示文件名徽章。

## 界面面板

- `sessions`：搜索、打开、重命名、删除、分支、回退、导出
- `tasks`：Todo、后台任务、定时任务
- `workers`：Worker 状态/重启/终止、Team
- `memory`：记忆条目与 MEMORY.md 索引
- `approvals`：有效令牌、工具规则、策略规则

## 插件命令

`CommandResult.action == "prompt"` 时，界面应把 `text` 作为用户消息发给模型，
而不是当作普通提示展示。

## Todo 清单

`controller.todos()` 返回：

```python
[{"content": str, "status": "pending"|"in_progress"|"completed", "activeForm": str}]
```

清单在引擎重建后仍然保留，前端可以在 `turn_end` / `tool_result` 后刷新。

## 会话元数据

`list_sessions()` / `search_sessions()` 的条目：

```python
{"id": str, "workspace": str, "title": str, "created_at": float,
 "usage": {...}, "match": str}
```

## 斜杠命令

```python
from codingagent.app.commands import CommandRegistry
result = CommandRegistry(controller).run("/status")
# CommandResult(text, action, ok)；action ∈ {"new","clear","reload","quit","prompt", None}
```

`action == "prompt"` 表示这是插件自定义命令：把 `text` 当作一条用户消息发给模型
（不要展示成普通提示）。

## Settings

字段：`provider` `model` `api_key` `base_url` `compat_profile` `max_tokens`
`effort` `thinking` `permission_mode` `workspace` `enabled_plugins`
`auto_compact_tokens` `permission_rules` `sandbox` `telemetry` `prompt_cache`
`fallback_models` `policy_rules`。

修改后调 `settings.save()` 与 `controller.apply_settings(settings)`。
