# 后端架构设计

## 适用范围

本文覆盖本地 FastAPI 服务、Agent 引擎、工具、安全与模型供应层的架构约定。整个后端运行在桌面应用的单进程内：HTTP 服务跑在 daemon 线程，引擎 turn 跑在工作线程，无独立微服务、无自有数据库，持久化全部走本地文件。

## 服务边界

分层与调用方向（只允许上层依赖下层）：

| 层 | 模块 | 职责 |
|---|---|---|
| 服务层 | `server/` | HTTP/SSE/WS 路由、静态托管、原生窗口与对话框；只做协议适配，不写业务规则 |
| 应用层 | `app/` | `AgentController` 统筹会话、引擎装配、MCP/插件、技能、运维连接、设置、成本、遥测 |
| 引擎层 | `engine/` | agentic 循环、会话存储、压缩、Task/Worker/Team、cron、MCP/LSP 客户端 |
| 工具层 | `tools/` | 注册给模型的约 50 个工具，统一在 `registry.py` 装配；工具不感知 UI 形态 |
| 安全层 | `security/` | 权限模式、策略引擎、沙箱、路径作用域、Bash 校验、审批令牌、脱敏 |
| 供应层 | `providers/` | 唯一的 OpenAI 兼容 Provider、缓存、预检、重试 |
| 运维层 | `app/ops/` | SSH/数据库/Redis/ES/Docker 会话，既可被面板 API 使用，也经 `tools/ops.py` 暴露给模型 |

边界约定：

- 一个服务实例拥有一个 `AgentController`（`runner.py` 装配），控制器对上层暴露进程内直接调用，不做序列化。
- 引擎与工具通过 `EventSink` / `ApprovalSink` 两个抽象接口向外发声，UI 形态（Web、测试、未来的其他壳）只替换这两个 sink，引擎不改。
- 跨线程协调只允许经过 `ServerBridge`：事件 fan-out、审批队列、turn 锁、取消事件。

## CLI 接入面

控制台入口 `codingagent`（`src/codingagent/__main__.py`，声明于 `pyproject.toml` 的 `[project.scripts]`）：

| 参数 | 契约 |
|---|---|
| `--workspace, -w <path>` | 覆盖启动工作区 |
| `--config <path>` | 配置文件路径，默认 `~/.codingagent/config.json` |
| `--model <name>` | 覆盖配置中的模型 |
| `--check` | 只运行 `app/diagnostics.doctor` 环境检查并打印结果，退出码 0，不打开窗口 |
| `--ui auto\|desktop\|window\|web` | `web` 走系统浏览器，其余走 pywebview 原生窗口（不可用时自动回退浏览器） |

启动时还会做两项环境修正：macOS 下注入 certifi CA 包；清理代理环境变量中含 IPv6 字面量的 `NO_PROXY` 条目。

进程内另有一套斜杠命令（`app/commands.py`）：分发表注册了 34 个内建命令，覆盖会话、Git、模型、权限、技能、插件、MCP、doctor 等，由聊天输入而非 shell 触发；`/plan` 是唯一显式预留、返回"尚未实现"的命令（`names()` 清单比实际分发少 `/import`、`/share` 两个入口）。插件可注册同名斜杠命令，优先级高于内建分发。

## API 接入面

协议：HTTP/1.1（uvicorn，仅绑 `127.0.0.1` 随机端口）+ SSE + WebSocket 代理；所有 `/api/*` 与 `/ws/*` 强制令牌鉴权。

- 令牌：启动时 `secrets.token_urlsafe(24)` 生成一次性 token，经 `X-API-Token` 头、`Authorization: Bearer` 或 `?token=` 查询参数提交，不匹配返回 401。
- CORS 仅允许 `http://127.0.0.1` 与 `http://localhost`（令牌才是真实屏障）。
- 返回结构：成功为业务 JSON；失败统一 `HTTPException`（如重复发送 409、前端未安装 404）。
- 路由全量定义在 `server/api.py` 的 `create_app(bridge, token, static_dir=None)` 工厂中，按功能域分组：

| 域 | 主要路由 |
|---|---|
| 元状态 | `GET /api/state`、`GET /api/runtime` |
| 文件 | `/api/files/tree|list|content|search`、`PUT /api/files/content`、`create|rename|delete`、`POST /api/attach` |
| Git | `GET /api/git/status|diff|head|log|branches`，`POST /api/git/stage|commit|branches|switch` |
| 会话 | `POST/GET /api/sessions`、`search`、`/{id}` 的 `load|rename|delete|export|fork`、`POST /api/sessions/clear`（清空当前工作区全部历史） |
| 对话 | `POST /api/send`、`POST /api/stop` |
| 审批 | `POST /api/approvals/{id}/decide`，令牌 `GET/POST /api/approvals/tokens` 与 `revoke` |
| 运行时 | `POST /api/tasks/{id}/stop`、`/api/workers/{id}/restart|terminate`、`/api/cron/{id}/delete` |
| 工作区/沙箱 | `POST /api/workspace(/pick)`、`/api/permission-mode`、`GET+POST /api/sandbox` |
| 运维连接 | `GET/POST /api/connections`、`PUT/DELETE /api/connections/{id}`、`POST /api/connections/test` 与 `/{id}/test`（试连失败返回 200 + `{ok:false}`，不抛 5xx） |
| 浏览器 | `POST /api/browser/fetch`、`GET /api/browser/native`、`POST /api/browser/open` |
| 模型 | `GET/PUT /api/model`、`PUT /api/model/key`、`POST /api/model/test`、`GET/POST/PUT/DELETE /api/model-profiles` 与 `/{id}/activate`（多档案，各自独立网关/密钥） |
| 扩展能力 | `GET/POST/DELETE /api/mcp` 与 `/{name}/restart`（写全局 mcp.json 后自动重载工具注册表）、`GET /api/skills`、`GET/DELETE /api/skills/{name}`、`POST /api/skills/install` |
| 会话压缩 | `GET /api/session/tokens`（本地估算不耗 token）、`POST /api/session/compact`（先裁旧工具输出，超阈值再模型摘要） |
| 事件 | `GET /api/events`（SSE）、`GET /ws/{path}`（WebSocket 代理） |
| 静态 | `GET /`（入口页，纯静态返回 `index.html`，不做文件名改写或页面注入）、`GET /{path}`（受控静态文件，路径逃逸返回 404） |

SSE 事件契约（`bridge.HttpEventSink`）：`turn_start`、`text`、`thinking`、`tool_start`、`tool_result`、`usage`、`notice`、`approval`、`approval_decided`、`turn_end`、`idle`、`error`，每条带服务端 `ts`。审批是同步阻塞语义：引擎线程在队列上等待 UI 决策，10 分钟超时自动 deny。

## 数据流

1. **输入**：前端提交文本、`@path` 展开后的文件引用（`app/context.py`，含越界/二进制/超大保护）与附件（`app/attachments.py` 转多模态块）。
2. **处理**：控制器装配系统提示（项目记忆 + 技能段 + 记忆索引）→ 引擎循环调 `providers` 流式接口 → 模型返回工具调用 → 安全层裁决 → 工具执行（文件、Shell、Git、LSP、MCP、运维连接等）→ 结果回灌，直至回合结束；超阈值时 `compaction.py` 先裁工具输出再做模型摘要。
3. **输出**：全程经 sink → bridge → SSE 推给界面；审批与取消反向经 HTTP 回到 bridge 队列/事件。
4. **存储**（均在 `~/.codingagent/` 下）：
   - `config.json`：设置，`0600` 权限，API key 留空时回退环境变量；
   - `projects/<工作区哈希>/sessions/*.jsonl`：会话消息；
   - `connections.json`：运维连接配置，展示经 `redacted()` 脱敏；
   - `telemetry/events.jsonl`：可选遥测；
   - `webview-data/`：原生窗口持久化存储。
5. **外部依赖**：模型网关（用户配置的 OpenAI 兼容端点）、用户显式配置的 MCP/LSP 服务器与五类运维目标；除模型请求外无主动外连，浏览器抓取与外部站点窗口均由用户动作触发。

## 维护规则

- 每次服务边界、CLI/API 接入契约、数据流、存储或外部依赖发生变化后，必须检查并更新本文件。
- 新增路由必须挂 `auth` 依赖并归入上表的功能域；新增 SSE 事件必须同步 [app-flow.md](app-flow.md) 的事件清单。
- 能力完备度与已知限制的变化同时更新根目录 `PARITY.md`，两处不得互相矛盾。
