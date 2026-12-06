# codingagent

本地桌面 Coding Agent：单进程内运行 FastAPI 桥接服务与 Agent 引擎，通过 pywebview 原生窗口或浏览器提供界面。用户用自然语言描述任务，Agent 自主调用工具完成代码与运维工作，高危动作接受人工审批。所有数据保存在本机，模型请求走用户自配的 OpenAI 兼容网关。

## 特性

- **Agent 引擎**：agentic 循环、多工具回合、中断与自动恢复、上下文自动压缩、计划模式、流式输出。
- **约 50 个工具**：文件读写/搜索、Bash（同步与后台）、Git、Web 抓取、LSP、Notebook、Task/Worker/Team 协作、cron 定时任务、技能、插件、MCP、记忆库。
- **运维连接**：SSH、MySQL/PostgreSQL、Redis、Elasticsearch、Docker，可在面板操作，也可作为 `Ops*` 工具交给模型调用；写操作统一受授权门控。
- **安全体系**：三档权限模式、工具级 allow/deny/ask 规则、策略引擎、路径作用域、macOS 沙箱、Bash 危险命令校验、带时效与次数限制的审批令牌。
- **会话管理**：JSONL 本地落盘、搜索、分支（fork/rewind）、导出 Markdown、JSONL 共享包导入导出。
- **模型接入**：单一 OpenAI 兼容协议（任意网关）、token 预检、指数退避重试、fallback 模型链、成本统计。

能力完备度与已知限制见 [PARITY.md](PARITY.md)，基础设计文档见 [docs/basic/](docs/basic/)。

## 安装

要求 Python ≥ 3.11：

```bash
pip install -e .
# 含测试依赖
pip install -e ".[dev]"
```

## 运行

```bash
# 启动桌面应用（pywebview 不可用时自动回退系统浏览器）
codingagent

# 指定工作区 / 配置 / 模型
codingagent --workspace ./my-project --model gpt-4o

# 只用系统浏览器打开
codingagent --ui web

# 环境自检，不打开窗口
codingagent --check
```

首次使用在设置中填写 `base_url`、`model`、`api_key` 三项（key 留空时回退 `OPENAI_API_KEY` 环境变量），配置保存在 `~/.codingagent/config.json`（权限 0600）。

## 测试

```bash
.venv/bin/python -m pytest -q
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

前端从零重写中，接口契约与前端约束见 [docs/basic/frontend-guidelines.md](docs/basic/frontend-guidelines.md)。
