# 项目文件结构

## 项目定位

CodingMate（包名 `codingagent`）是一个本地桌面 Coding Agent：单进程内运行 FastAPI 桥接服务与 Agent 引擎，通过 pywebview 原生窗口或浏览器提供界面。运行入口是 `codingagent` 控制台脚本（`src/codingagent/__main__.py`），核心代码全部位于 `src/codingagent/`，按「服务层 → 控制层 → 引擎/工具/安全/供应层」分层。前端源码在 `web/`。

## 核心目录

```
codingAgent/
├── src/codingagent/
│   ├── __main__.py            # CLI 入口（参数解析、CA/代理环境修正、启动 runner）
│   ├── models.py              # 跨层数据模型（ToolCall、Usage、Block 等）
│   ├── server/                # 本地 HTTP 桥接层
│   │   ├── api.py             # FastAPI 应用与全部 REST/SSE/WS/静态路由（create_app 工厂）
│   │   ├── runner.py          # 进程入口：起 uvicorn 线程、开原生窗口或浏览器
│   │   ├── bridge.py          # ServerBridge：SSE fan-out、审批队列、turn 并发锁
│   │   ├── native_window.py   # 外部站点的 pywebview 原生子窗口
│   │   ├── browser_fetch.py   # 服务端网页抓取
│   │   ├── dialogs.py         # 原生文件夹选择对话框
│   │   └── web/               # 前端构建产物（index.html 入口；缺失时 / 返回 404）
│   ├── app/                   # 应用服务层
│   │   ├── controller.py      # AgentController：统筹引擎、会话、MCP、插件、Worker
│   │   ├── settings.py        # Settings 持久化（~/.codingagent/config.json）
│   │   ├── commands.py        # 斜杠命令注册表（34 个内建命令，/plan 预留未实现）
│   │   ├── attachments.py     # 附件（图片/PDF）解析为多模态块
│   │   ├── context.py         # @path 引用展开与保护
│   │   ├── skills.py / plugins.py / memory.py  # 技能、插件、项目记忆发现与安装
│   │   ├── git_ops.py / workspace.py / costs.py / telemetry.py / diagnostics.py
│   │   └── ops/               # 运维连接：SSH / 数据库 / Redis / ES / Docker
│   │       ├── store.py       # ConnectionProfile + ConnectionStore 持久化与脱敏
│   │       ├── ssh.py / database.py / redis.py / es.py / docker.py
│   │       └── __init__.py    # 活动会话登记，close_all() 退出统一释放
│   ├── engine/                # Agent 引擎层
│   │   ├── loop.py            # 核心 agentic 循环（工具调用 ↔ 结果回灌、中断、恢复）
│   │   ├── session.py         # 会话 JSONL 落盘/加载/列表/搜索
│   │   ├── compaction.py      # 上下文自动压缩
│   │   ├── tasks.py / workers.py     # 后台任务、Worker 与 Team 协作
│   │   ├── cron.py            # 定时任务
│   │   ├── mcp_client.py / lsp_client.py  # MCP / LSP 外部能力客户端
│   │   ├── hooks.py / events.py / memory_store.py
│   ├── tools/                 # 注册给模型的工具（约 50 个，registry.py 统一登记）
│   │   ├── registry.py        # 工具清单唯一装配点
│   │   ├── files.py shell.py git.py search.py web.py notebook.py lsp.py …
│   │   ├── tasks.py workers.py cron.py agent.py plan.py ask.py …
│   │   ├── browser.py        # Browser 工具：经 ego-browser CLI 操控 Ego Lite 浏览器
│   │   └── ops.py             # 运维五件套工具（OpsSql/Redis/EsSearch/Docker/RemoteExec）
│   ├── security/              # 安全层
│   │   ├── policy.py / policy_engine.py   # 权限模式与规则引擎
│   │   ├── sandbox.py / path_scope.py     # macOS 沙箱与路径作用域
│   │   ├── bash_check.py                  # Shell 命令六域校验
│   │   ├── approval_tokens.py            # 审批令牌（scope/过期/次数/吊销）
│   │   └── redact.py
│   └── providers/             # 模型供应层
│       ├── openai_compat.py   # 唯一 Provider：OpenAI 兼容流式/工具/重试退避
│       ├── registry.py cache.py preflight.py
├── web/                       # Vue 3 前端源码，build 后写入 server/web/
├── packaging/                 # macOS .app 打包规格与启动入口
├── scripts/build_dmg.sh       # 一键生成 CodingMate.app 与 .dmg
├── tests/                     # pytest 测试（55 个文件，按 test_<模块> 对应源码）
├── docs/basic/                # 本套基础文档
├── PARITY.md                  # 能力完备度清单
└── pyproject.toml             # 依赖、console_scripts、pytest 配置
```

前端产物放入 `server/web/`（由 `_WEB_DIR` 指向，也可用 `create_app(..., static_dir=)` 覆盖），唯一硬约定是入口名为 `index.html`；目录缺失时 `api.py` 返回 404「前端未安装」，服务本身正常。后端静态路由不做任何文件名改写或页面注入，启动状态由前端经 `/api/state`、`/api/model` 拉取。

## 文件组织规则

- 新增 HTTP 路由进 `server/api.py`，跨线程协调逻辑进 `server/bridge.py`，不要在路由里直接操作引擎内部状态。
- 新增模型可调用工具：在 `tools/` 建模块，并在 `tools/registry.py` 登记；未实现的工具禁止注册（注册表注释明确禁止 stub 工具）。
- 新增外部连接类型：在 `app/ops/` 建会话类，配置走 `ConnectionStore`，活动会话经 `ops/__init__.py` 登记以便统一释放。
- 跨层数据结构放 `models.py`；持久化设置只能进 `Settings`，不允许散落新配置文件。
- 新增文件时，应同步确认所在文件夹说明书是否需要更新。
- 跨模块移动文件时，应更新本文件中的目录结构和职责说明。

## 维护规则

- 每次新增、删除、移动目录或核心文件后，必须检查并更新本文件。
- 本文档只记录项目结构事实，不承载具体功能需求细节；功能边界看 [prd.md](prd.md)，接口契约看 [backend-structure.md](backend-structure.md)。
