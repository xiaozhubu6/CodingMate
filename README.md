# CodingMate（codingagent）

本地桌面 Coding Agent：单进程内运行 FastAPI 桥接服务与 Agent 引擎，通过 pywebview 原生窗口或浏览器提供界面。产品界面名为 CodingMate，命令行入口仍是 `codingagent`。用户用自然语言描述任务，Agent 自主调用工具完成代码与运维工作，高危动作接受人工审批。所有数据保存在本机，模型请求走用户自配的 OpenAI 兼容网关。

## 特性

- **Agent 引擎**：agentic 循环、多工具回合、中断与自动恢复、上下文自动压缩、计划模式、流式输出。
- **约 50 个工具**：文件读写/搜索、Bash（同步与后台）、Git、Web 抓取、LSP、Notebook、Task/Worker/Team 协作、cron 定时任务、技能、插件、MCP、记忆库。
- **运维连接**：SSH、MySQL/PostgreSQL、Redis、Elasticsearch、Docker，可在面板操作，也可作为 `Ops*` 工具交给模型调用；写操作统一受授权门控。
- **安全体系**：三档权限模式、工具级 allow/deny/ask 规则、策略引擎、路径作用域、macOS 沙箱、Bash 危险命令校验、带时效与次数限制的审批令牌。
- **会话管理**：JSONL 本地落盘、搜索、分支（fork/rewind）、导出 Markdown、JSONL 共享包导入导出。
- **模型接入**：单一 OpenAI 兼容协议（任意网关）、token 预检、指数退避重试、fallback 模型链、成本统计。

能力完备度与已知限制见 [PARITY.md](PARITY.md)，基础设计文档见 [docs/basic/](docs/basic/)。

## 安装（开发）

要求 Python ≥ 3.11、Node.js（前端）：

```bash
# Python
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 前端依赖（首次或 web/package.json 变更后）
cd web && npm install && cd ..
```

日常改前端后需要进产物目录时：

```bash
cd web && npm run build
```

产物会写到 `src/codingagent/server/web/`，由后端同源托管。

## 打开系统（开发）

推荐用虚拟环境里的入口：

```bash
# 浏览器 UI（联调 / 截图常用）
.venv/bin/codingagent --ui web --workspace .

# 原生桌面窗口（pywebview；不可用时回退浏览器）
.venv/bin/codingagent --ui desktop --workspace .

# 自动选择界面形态
.venv/bin/codingagent

# 指定工作区 / 模型
.venv/bin/codingagent --workspace ./my-project --model gpt-4o

# 环境自检，不打开窗口
.venv/bin/codingagent --check
```

启动成功后终端会打印入口 URL（带一次性 `token=`）。`--ui web` 时用系统浏览器打开该地址；`--ui desktop` 时直接进原生窗口。

未指定 `--workspace` 且尚未选定过项目时，界面会先要求选择项目文件夹，不会自动打开家目录。选定后会记住该项目。

首次使用在设置中填写 `base_url`、`model`、`api_key`（key 留空时回退 `OPENAI_API_KEY`），配置保存在 `~/.codingagent/config.json`（权限 0600）。未配置密钥时会打开设置中的模型页。

## 打包（macOS .app / .dmg）

在仓库根目录一键构建桌面安装包：

```bash
./scripts/build_dmg.sh
```

产物：

- `dist/CodingMate.app` — 可直接 `open dist/CodingMate.app`
- `dist/CodingMate-<version>-macos-<arch>.dmg` — 分发用，拖进「应用程序」即可安装

指定版本号：

```bash
CODINGMATE_VERSION=0.1.1 ./scripts/build_dmg.sh
```

安装后打开：

```bash
open -a CodingMate
```

更细的前置条件、脚本步骤与 Gatekeeper 说明见 [packaging/README.md](packaging/README.md)。

## 测试

```bash
.venv/bin/python -m pytest -q
# 前端单测
cd web && npm run test
```

## 架构概览

```
pywebview 窗口 / 浏览器（server/web/ 静态前端）
        │  REST（X-API-Token）+ SSE /api/events
        ▼
FastAPI（127.0.0.1 随机端口，一次性令牌）  server/api.py
        ▼
AgentController（app/controller.py，进程内调用）
        ▼
engine / tools / security / providers / app.ops（分层，不感知 UI 形态）
```

| 目录 | 职责 |
|---|---|
| `src/codingagent/server/` | HTTP/SSE/WS 桥接、静态托管、原生窗口与对话框 |
| `src/codingagent/app/` | 控制器、设置、斜杠命令、技能/插件、附件、运维连接 |
| `src/codingagent/engine/` | agentic 循环、会话存储、压缩、Task/Worker/cron、MCP/LSP |
| `src/codingagent/tools/` | 注册给模型的工具，统一在 `registry.py` 装配 |
| `src/codingagent/security/` | 权限策略、沙箱、路径作用域、审批令牌、脱敏 |
| `src/codingagent/providers/` | OpenAI 兼容 Provider、缓存、预检、重试 |
| `tests/` | pytest 测试，按 `test_<模块>` 对应源码 |

前端源码在 `web/`，构建产物由后端同源托管。接口契约与前端约束见 [docs/basic/frontend-guidelines.md](docs/basic/frontend-guidelines.md)。
