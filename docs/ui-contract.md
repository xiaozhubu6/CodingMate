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
| GET | `/api/state` | 工作区、模型、权限模式、沙箱状态、运行状态、会话 id |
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
| GET | `/api/sessions` | 会话列表（元数据，created_at 倒序） |
| GET | `/api/sessions/search?q=` | 标题/正文搜索，`match` 字段为命中片段 |
| GET | `/api/sessions/{id}` | 会话详情（消息块，供恢复渲染）；非当前会话会切换后端当前会话 |
| POST | `/api/sessions/{id}/load` | 切换当前会话；运行中 409，不存在 404 |
| POST | `/api/sessions/{id}/rename` | body `{title}`；空标题 400，不存在 404 |
| POST | `/api/sessions/{id}/delete` | 删除；删当前会话后端自动新建；运行中 409 |
| GET | `/api/sessions/{id}/export` | 导出 Markdown（RFC 5987 文件名，中文走 filename*） |
| POST | `/api/permission-mode` | body `{decision}` ∈ read_only/workspace_write/full_access，持久化 |
| GET | `/api/sandbox` | 返回 `{enabled, available}`；available=false 仅表示平台不支持 |
| POST | `/api/sandbox` | body `{enabled}`；同步 `state["sandbox"]`（Bash/任务/插件实际读取位）并落盘；不支持的平台开启返回 400 |
| POST | `/api/browser/fetch` | body `{url}`，仅 http/https；后端 httpx 抓取并提取纯文本，返回 `{url, final_url, status, content_type, title, text}`，2MB 上限；非 HTML 资源 text 为空，失败 400 |
| GET | `/api/model` | provider/model/effort/别名表/Key 是否已配置（**不回传明文 Key**） |
| PUT | `/api/model` | body `{model?, effort?}`；grok/kimi 自动路由 provider，保存并热重建引擎；空模型 400，运行中 409 |
| PUT | `/api/model/key` | body `{api_key?, base_url?, provider?, compat_profile?}`；空 api_key 表示不改已有 Key |
| POST | `/api/model/test` | 真实发一次 16-token ping，返回 `{ok, latency_ms, reply}` 或 `{ok:false, error}` |
| GET | `/api/git/status` | `{is_repo, branch, ahead, behind, changes[{path,state,staged,orig?}], staged[], history[{h,msg,t}]}`；非仓库返回 `is_repo:false`（200） |
| GET | `/api/git/diff?path=&base=&staged=` | unified diff 文本；`path` 越界 403 |
| GET | `/api/git/head?path=` | HEAD 版本内容（diff 基线），未跟踪时 `content:null`；越界 403 |
| GET | `/api/git/log?limit=` | 提交历史 `{h,msg,t}`，limit 收敛到 1–200；非仓库空列表 |
| GET | `/api/git/branches` | `{current, branches[]}`；非仓库 409 |
| POST | `/api/git/stage` | body `{path, staged}`；未跟踪文件取消暂存返回 400，非仓库 409 |
| POST | `/api/git/commit` | body `{message}`，只提交暂存区，返回真实短 hash；空暂存区/空信息 400 |
| POST | `/api/git/branches` | body `{name, checkout}`；非法分支名 400，运行中 409 |
| POST | `/api/git/switch` | body `{name}`；运行中 409，切换失败 400 |

所有写路径复用 `security/path_scope.resolve_in_workspace`，符号链接逃逸同样拒绝。

## 3. SSE 事件类型

| event.type | 负载 | 前端处理 |
|---|---|---|
| `turn_start` | — | 进入 planning 态 |
| `text` | `{text}` | 累加到当前 Markdown 气泡 |
| `thinking` | `{text}` | 折叠「思考过程」块，rAF 节流增量更新 |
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

**已 Live**：文件树/读写/保存、工作区选择与切换、对话流（文本/思考块/工具卡/审批/停止）、
权限模式、token 计数、连接状态、
会话管理（侧栏真实列表/防抖搜索/切换恢复历史消息/重命名/删除二次确认/Markdown 导出、
新建会话；回合结束自动刷新列表）、
Markdown/HTML 可视化预览（编辑器顶部预览按钮，独立 `preview:` tab；
MD 走 vendored `marked`（GFM：表格/任务列表），HTML 与 MD 均渲染进沙箱 iframe srcdoc，
脚本可运行但不允许同源（隔离主应用），注入 `<base href="/ws/<目录>/">` 使相对
css/js/图片可加载；`GET /ws/{path}` 为只读文件服务（免 token，路径穿越防护 + nosniff）；
保存文件后自动刷新对应预览，主题切换联动重渲染）、
模型配置（设置 Tab：模型/effort 下拉真实切换并热重建引擎、Key/BaseURL 保存、
真实 ping 测试连接；标题栏与 AI 面板下拉同步；GET/PUT `/api/model*`）、
Git 面板（分支/ahead·behind/改动列表/历史全部来自 `GET /api/git/status`；暂存与取消
暂存、提交（只提交暂存区，返回真实 hash）、新建与切换分支走对应写端点；分支菜单、
`toggleStage`、`openDiffFor`（以 HEAD 版本为 diff 基线）、`Backend.call` 的 `git.*`
分支由 app-live.js 接管；`/api/git/*` 全部复用 `app/git_ops.py`，与斜杠命令同一份
仓库状态，回合结束后自动刷新）、
内置浏览器（localhost/127.0.0.1/::1 走真实 iframe 直连本地开发服务器，外部地址经
`POST /api/browser/fetch` 由后端 httpx 抓取、stdlib HTMLParser 提取标题/正文，
2MB/200KB 正文上限，非 HTML 资源如实标注「无可提取正文」，失败只显示错误+重试、
不伪造内容；`file:` 地址复用 `/api/files/content` 渲染真实工作区文件；外部抓取正文
通过现有「加入 AI 上下文 / 发送给 AI」入会话；macOS 系统代理无法回连 loopback，
私有地址强制 `trust_env=False` 绕过代理、公网地址仍走系统代理；每标签单调序号丢弃
过期异步渲染；侧栏硬编码「本地预览」段与收藏/`FILE_CONTENT` 种子在 Live 启动时清空；
仅浏览器式交互（点击/表单/登录态）不支持）、
macOS 沙箱开关（设置页；`GET/POST /api/sandbox` 双写运行态与 config.json，即时生效
并持久化，平台不支持时置灰；Config 工具的 sandbox 键同步修到顶层 state）。

**仍为 Mock（2026-11-25 实测，按 6 个活动栏模块归类）**：

统计口径（可在 `server/web/index.html` 复核）：

- `demoToast(...)` 假操作触发点 **14 处**（不计 `const demoToast=` 定义行）。
  Live 下已不可达 8 处：Git 3 处（提交改走真实 hash 分支、`branchMenu` 被整体接管）、
  集成页模型卡 2 处（models 分类的原型 `.int-grid` 被 app-live.js 移除）、
  首次引导 2 处（向导在 Live 隐藏）、沙箱开关 1 处（真实落盘）。
  仍可触发的假操作 6 处调用点：分支会话、检查点恢复、Docker 操作、连接测试、连接创建、MCP 重启；
  其中设置开关那一行由 4 个开关共用，除沙箱外仍有 3 个按实例触发假提示。
- `Backend.call(...)` 假端点 **7 个 / 8 处调用**（`model.test` 有 2 处；`S.backendUrl`
  为空时统一走 `demoResult()` 返回硬编码结果。Live 下 `git.*` 已被 app-live.js 改打真实
  `/api/git/*`，两处 `model.test` 分别因 models 分类卡片重建与首次引导隐藏而不可达），
  实际仍回退 Demo 的是 `docker.action`、`connection.test`、`mcp.restart`、
  `checkpoint.restore`、`approval.decide` 5 个（最后者仅 Plan tab 旧入口，
  对话流里的审批卡走 `/api/approvals/{id}/decide` 已 Live）
- 非空种子假数据集合 **13 个**（`S.connections/mcp/providers/plugins/skills/hooks/
  tasks/terminals/logs/outputLogs/tokens/context/docker` 等）
- 早期 roadmap 的「59 处」是更宽口径（含每个种子条目）；当前以上述三类可 grep 的
  结构性残留为准，随里程碑逐一对接后归零。

| 模块 | 仍为 Mock 的功能 | 假操作 / 假数据 | 后端现状 | 对接里程碑 |
|---|---|---|---|---|
| **Explorer** | 检查点文件快照恢复、Diff Review hunk 接受/拒绝、全局内容搜索、新建/重命名/删除文件 | 仅 `checkpoint.restore` 假端点 + 检查点 demoToast；Git 侧 3 处 demoToast（提交、新建分支、切回 main）在 Live 下已被 app-live.js 覆盖，不再触发 | Git 状态/暂存/提交/分支已 Live（`/api/git/*` → `app/git_ops.py`）；文件增删改/搜索/hunk/文件快照 API 缺 | M2、M7 |
| **AI Assistant** | 会话分支（fork）、Plan 批准门、Context/Activity 面板、原型 Plan 卡内的审批回传 | demoToast 1 处（分支会话）；`approval.decide` 假端点（对话流里的真实审批卡已 Live，此为 Plan tab 旧入口）；`S.context`、`S.activity` 种子 | 会话主链路已 Live；fork_session、计划模式有，门控/快照待包 | M7（fork 随 M7） |
| **Runtime** | 终端会话（新建/关闭/seed 输出）、后台任务列表、输出频道日志（uvicorn/agent/git） | `S.terminals`、`S.tasks`、`S.logs`、`S.outputLogs` 4 个种子集合；终端按钮 demo | engine 后台 Bash、tasks 注册表有；缺任务输出 SSE 通道，真 PTY 二期 | M4 |
| **Browser** | （已 Live，不在 Mock 列表）本地 iframe 渲染 localhost，外部页走 `/api/browser/fetch` 真抓取；仅浏览器式交互（点击/表单/登录态）不支持 | — | `server/browser_fetch.py` httpx + 正文提取已接端点 | 已完成 |
| **Integrations** | Docker 容器/镜像操作、连接（SSH/MySQL/Redis/ES）测试与增删、MCP 重启、Skills/Plugins/Hooks 开关 | demoToast 6 处；`docker.action`、`connection.test`、`mcp.restart` 假端点（原型的 `model.test`/Key 保存卡片在 models 分类已被真实卡片替换，Live 下不可达）；`S.connections/mcp/providers/plugins/skills/hooks/docker` 7 个种子集合 | `app/ops/*` 全套现成、McpManager/skills/plugins store 有；缺 HTTP 端点与 0600 凭据存储接线 | M5、M6 |
| **设置** | 首次引导（firstrun 环境自检/跳过）、Parity 自检页、缓存/遥测/prompt cache 三个开关仅本地态不持久化 | demoToast 2 处（firstrun）；`renderParityTab`、`renderDocTab` 静态页 | 模型/Key/权限/沙箱已 Live；其余偏好字段 Settings 已有部分 | 穿插 M5–M7 |

**Live 边界说明**：`app-live.js` 无 `?token=` 时整体 no-op，原型仍可纯 Demo 运行；
Live 模式下未接管的功能继续走原型假数据并带「Demo 模拟 ·」前缀，不会伪装成真实结果。
当前 app-live.js 接管 18 个原型符号（`rg '^[A-Za-z_$]+(\.[a-z]+)? = (async )?function'`
可复核，得 19 行是因为 `renderSettingsTab` 分两段链式接管），后端注册 35 个 `/api/*` 路由
（含 9 个 `/api/git/*`、8 个 `/api/sessions*`、`/api/browser/fetch`、`/api/sandbox`）。

## 7. 打包

**暂不纳入规划（2026-11 决定，先聚焦功能与体验）。** 以下仅存档，不在当前里程碑内：
PyInstaller 打 Python + 静态前端（server/web 作为数据文件），macOS .app/.dmg、
Windows 安装包、苹果公证 / Windows 签名、自动更新全部搁置，需要时再单独立项。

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

例外：`sandbox` 不经 apply_settings，走 `GET/POST /api/sandbox`。
POST 同时写 `settings.sandbox`（落盘，重启保持）与运行态 `state["sandbox"]`
（Bash / 后台任务 / 插件工具实际读取位），无需重建引擎即生效。
Agent 也可经 `Config` 工具改 `sandbox`，只写运行态、不落盘。
沙箱语义：仅 macOS `sandbox-exec`，只拦截工作区外文件写入，网络不受限；
`docker -v` 挂载写宿主路径可绕过该写屏障。
