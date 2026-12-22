# 项目技术栈

## 运行环境

- 语言：Python ≥ 3.11（开发与验证环境为 3.12），纯后端、无自有数据库。
- 形态：本地桌面应用。进程内启动只绑 `127.0.0.1` 随机端口的 FastAPI 服务，前端为 pywebview 原生窗口或系统浏览器（见 [app-flow.md](app-flow.md)）。
- 平台：macOS（沙箱依赖 `sandbox-exec`）、Windows（WebView2）；Linux 可跑服务层，桌面窗口能力未作为目标。
- 模型协议：只支持单一 OpenAI 兼容协议（`base_url` / `model` / `api_key` 三项），OpenAI、DashScope、xAI、Ollama 及任意网关统一走一个客户端，不内置其他厂商原生协议。

## 核心依赖

声明于 `pyproject.toml`：

| 依赖 | 用途 |
|---|---|
| fastapi + uvicorn | 本地 HTTP 服务、REST API、SSE 事件流、静态前端托管 |
| httpx | OpenAI 兼容客户端、MCP HTTP、ES REST、浏览器抓取 |
| pywebview | 原生窗口外壳与外部站点子窗口（缺失时回退系统浏览器） |
| paramiko | 运维面板 SSH 连接与远程执行 |
| pymysql / psycopg[binary] | 运维面板 MySQL / PostgreSQL 连接 |
| redis | 运维面板 Redis 连接 |
| Docker CLI（系统命令，非 pip 依赖） | 运维面板容器/镜像管理，支持 `DOCKER_HOST` |

数据存储全部基于本地文件，无额外服务端中间件：

- `~/.codingagent/config.json`：持久化设置（含 API key，写入后强制 `0600` 权限）。
- `~/.codingagent/projects/<工作区哈希>/sessions/*.jsonl`：会话记录。
- `~/.codingagent/webview-data/`：原生窗口的浏览器持久化存储（登录态跨重启保留）。

## 工具链

- 安装：`pip install -e .`（dev 额外依赖：`pip install -e ".[dev]"`，提供 pytest）。
- 启动：`codingagent`（等价 `python -m codingagent`），参数见 [backend-structure.md](backend-structure.md) 的 CLI 接入面。
- 环境自检：`codingagent --check`，输出 doctor 诊断文本后退出。
- 测试：`.venv/bin/python -m pytest -q`（配置见 `pyproject.toml` 的 `[tool.pytest.ini_options]`，`pythonpath=src`、`testpaths=tests`；当前 55 个测试文件、417 个用例）。
- 前端：`web/` 下 Vue 3 工程，`npm run build` 产物写入 `src/codingagent/server/web/`。
- macOS 打包：`./scripts/build_dmg.sh` 生成 `dist/CodingMate.app` 与 `.dmg`。自动更新、Windows `.exe`、应用公证尚未做。

## 维护规则

- 每次新增、移除或升级核心依赖、运行时和工具链后，必须检查并更新本文件。
- 新增需要长驻服务或外部二进制的能力时，在核心依赖表中注明是 pip 依赖还是系统命令。
