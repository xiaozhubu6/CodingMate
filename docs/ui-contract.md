# 前后端接口契约

> 2026-11 起 UI 走 **Web 桥接架构（路线 B）**：FastAPI 本地服务 + 浏览器/pywebview 前端，
> 旧 Flet 包 `src/codingagent/ui/` 已弃用（git 历史中保留）。
> 本文档上半部分是 Web 层契约；下半部分的 AgentController / EventSink 等 Python 契约仍然有效，
> 由 `src/codingagent/server/` 适配为 HTTP + SSE。

## 1. 架构总览

```
浏览器 / pywebview 窗口
  server/web/index.html（v4 原型）
  server/web/app-live.js（Live 适配层，无 token 时整个文件 no-op = 纯 Demo）
        │  REST（X-API-Token 或 ?token=）
        │  SSE  /api/events
        ▼
FastAPI（127.0.0.1 随机端口，一次性 token）  src/codingagent/server/api.py
        │
        ▼
AgentController（app/controller.py，进程内直接调用，无序列化）
        │
        ▼
Engine / Tools / Security / Providers（既有分层，不感知 UI 形态）
```

- 服务只绑 loopback，启动时 `secrets.token_urlsafe(24)` 生成令牌；无令牌一律 401。
- 引擎回调经 `ServerBridge`（bridge.py） fan-out 给所有 SSE 订阅者；
  审批请求经队列阻塞引擎线程，UI POST 决定后放行（10 分钟超时自动 deny）。
- 同一时刻只允许一个 turn（`bridge.running` 锁，重复发送返回 409）。

## 2. HTTP 端点（当前已实现）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/state` | 工作区、模型、权限模式、运行状态、会话 id |
| GET | `/api/files/tree` | 工作区文件树，节点形状 `{n, c?}` |
| GET | `/api/files/content?path=` | 读文件；越界 403，不存在 404 |
| PUT | `/api/files/content?path=` | 写文件（body `{content}`），自动建父目录 |
| POST | `/api/workspace/pick` | 弹**系统原生**文件夹选择器，取消返回 `{path: null}` |
| POST | `/api/workspace` | body `{path}`；运行中切换返回 409 |
| POST | `/api/send` | body `{text}`，异步启动 turn，事件走 SSE |
| POST | `/api/stop` | 置位取消 Event |
| POST | `/api/approvals/{id}/decide` | body `{decision}` ∈ once/session/always/deny |
| GET | `/api/events` | SSE 事件流（EventSource 只能用 `?token=`） |
| POST | `/api/sessions` | 新建会话 |
| GET | `/api/sessions` | 会话列表 |
| POST | `/api/permission-mode` | body `{decision}` ∈ read_only/workspace_write/full_access，持久化 |
| GET | `/api/model` | provider/model/effort/别名表/Key 是否已配置（**不回传明文 Key**） |
| PUT | `/api/model` | body `{model?, effort?}`；grok/kimi 自动路由 provider，保存并热重建引擎；空模型 400，运行中 409 |
| PUT | `/api/model/key` | body `{api_key?, base_url?, provider?, compat_profile?}`；空 api_key 表示不改已有 Key |
| POST | `/api/model/test` | 真实发一次 16-token ping，返回 `{ok, latency_ms, reply}` 或 `{ok:false, error}` |

所有写路径复用 `security/path_scope.resolve_in_workspace`，符号链接逃逸同样拒绝。

## 3. SSE 事件类型

| event.type | 负载 | 前端处理 |
|---|---|---|
| `turn_start` | — | 进入 planning 态 |
| `text` | `{text}` | 累加到当前 Markdown 气泡 |
| `thinking` | `{text}` | 暂不入聊天流（预留） |
| `tool_start` | `{id, name, args}` | 插入运行中工具卡片 |
| `tool_result` | `{id, name, output, is_error}` | 卡片置完成/失败并附输出 |
| `approval` | `{id, tool, args, reason}` | 插审批卡片，四选一 POST decide |
| `approval_decided` | `{id}` | 清理待审批标记 |
| `notice` | `{text}` | 通知行 |
| `usage` | `{usage: {input_tokens, output_tokens, ...}}` | 累加状态栏 token |
| `turn_end` | `{summary}` | completed 态 |
| `error` | `{error}` | failed 态 + 错误气泡 |
| `idle` | — | 回合线程结束，回 idle |

15 秒无事件发 `: ping` 注释保活；断线由 EventSource 自动重连（retry 3000）。

## 4. 前端适配层约定（app-live.js）

- 原型函数通过**全局重写**接管（`openFile = ...`、`switchWorkspace = ...`）；
  注意原型中 `$("#tb-proj").onclick = openFolderPicker` 绑定的是旧函数对象，
  重写后必须重新绑定一次。
- 新增后端能力的顺序：api.py 加端点 → app-live.js 接管对应原型函数 → 原型本体保持可 Demo。
- 无 `?token=` 打开 index.html 时适配层整体 no-op，原型 Demo 行为不许破坏。
- 文件读写以 `FILE_CONTENT[rel]` 为缓存；打开未缓存文件时异步拉取。

## 5. 性能实测（2026-11，本机 darwin）

| 环节 | 实测 |
|---|---|
| localhost HTTP 往返（TestClient 均值） | ~4 ms |
| osascript 选择器进程冷启动 | 90–140 ms |
| 文件夹选择器全链路（点击 → 系统弹窗出现） | ~150 ms，低于人眼可感阈值（~200 ms） |
| SSE 单事件投递 | 毫秒级，模型 token 间隔通常 10–100 ms，开销被淹没 |

结论：**FastAPI 本地回环不会让操作变慢**。选择器的耗时主要是 osascript 子进程启动，
不是 HTTP；用户在弹窗里选文件夹的秒级等待才是主耗时，两种架构都一样。
真正的架构差异是浏览器沙箱拿不到绝对路径，必须由后端代弹原生对话框。

升级路径（shortcut）：装上 pywebview 后可改用其窗口内 `create_file_dialog()`，
省掉 osascript 子进程，弹窗变为进程内调用；当前 osascript + tkinter 子进程方案在
无 pywebview 时也能工作，不必提前优化。

## 6. 页面对接状态（Live / Mock）

**已 Live**：文件树/读写/保存、工作区选择与切换、对话流（文本/工具卡/审批/停止）、
权限模式、token 计数、连接状态、新建会话（仅按钮）、
Markdown/HTML 可视化预览（编辑器顶部预览按钮，独立 `preview:` tab；
MD 走 vendored `marked`（GFM：表格/任务列表），HTML 与 MD 均渲染进沙箱 iframe srcdoc，
脚本可运行但不允许同源（隔离主应用），注入 `<base href="/ws/<目录>/">` 使相对
css/js/图片可加载；`GET /ws/{path}` 为只读文件服务（免 token，路径穿越防护 + nosniff）；
保存文件后自动刷新对应预览，主题切换联动重渲染）、
模型配置（设置 Tab：模型/effort 下拉真实切换并热重建引擎、Key/BaseURL 保存、
真实 ping 测试连接；标题栏与 AI 面板下拉同步；GET/PUT `/api/model*`）。

**仍为 Mock（按建议对接顺序）**：

| 优先级 | 页面 | 后端现成能力 | 缺口 |
|---|---|---|---|
| P2 | 会话列表/恢复/分支/导出 | SessionStore 全套 | 列表接线 + 切换/删除端点 |
| P2 | 终端/任务面板 | engine 后台 Bash、tasks 注册表 | PTY 或任务输出 SSE 通道 |
| P3 | Integrations/Models 多 provider 卡片 | `/api/model*` 已有单 provider 能力 | 多配置档案化 |
| P3 | Plan / Diff Review | 计划模式、session rewind | hunk 级应用、文件快照 API |
| P3 | Docker / SSH / DB / Redis / ES | app/ops 全套 | 纯前端对接 |
| P3 | MCP / Skills / Plugins 管理 | McpManager、skills/plugins store | 列表/重启/开关端点 |
| P4 | 浏览器 Tab、检查点快照、通知中心 | 部分无 | 需新后端能力 |

## 7. 打包

PyInstaller 打 Python + 静态前端（server/web 作为数据文件）：
macOS 出 .app 后 `hdiutil` 生成 .dmg；Windows 出单 exe 后 Inno Setup 做安装包。
分发前需苹果公证 / Windows 代码签名，否则有未签名警告。

---

## AgentController（Python 进程内契约，仍然有效）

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

## 界面面板（Python 侧能力清单；Web 端对接进度见第 6 节）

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
