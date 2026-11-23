# Coding Agent

一个仿 Claude Code 的桌面编程助手：Flet 界面 + 独立 agent 引擎，全部 Python。

## 运行

```bash
cd /Users/zhuqilong/dev/codingagent/codingAgent

# 首次
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"

# 打开窗口（本地 HTTP 服务 + Web UI；window 模式在缺少 pywebview 时自动回退浏览器）
.venv/bin/codingagent --workspace /path/to/your/project
.venv/bin/codingagent --ui web   # 强制浏览器
```

也可以直接进入虚拟环境后用 `python -m codingagent`。

Web 架构（路线 B）：`codingagent/server/` 是 FastAPI + SSE 本地桥接层，
监听 127.0.0.1 随机端口，启动时生成一次性令牌（header `X-API-Token` 或 `?token=`）。
前端在 `codingagent/server/web/`（由 v4 原型加 `app-live.js` 适配层构成），
无令牌打开 `index.html` 时仍是纯 Demo 原型。

首次启动 Flet 会自动下载桌面客户端（仅一次）。python.org 版 Python 缺少 CA 证书，
启动时会自动挂 `certifi` 的证书包。

## 配置

模型只走 OpenAI 兼容协议，设置里填三项即可调用：

- `base_url`：网关地址（如 `https://dashscope.aliyuncs.com/compatible-mode/v1`），留空用 OpenAI 官方
- `model`：模型名，填什么就发什么，不做别名转换
- `api_key`：设置里的 API Key；留空时回退环境变量 `OPENAI_API_KEY`

设置 `telemetry: true` 后，每轮事件的摘要会追加到 `~/.codingagent/telemetry/events.jsonl`，
凭证会被脱敏。默认关闭。

其他设置项：

- `prompt_cache: true`：对完全相同的请求做磁盘完成缓存（默认 1 小时 TTL）。注意它可能返回陈旧的工具结果。
- `fallback_models: ["备用模型名"]`：主模型调用失败时按顺序尝试，必须与主模型在同一网关上。
- `policy_rules: [{...}]`：优先级规则，支持 `tool` / `path_prefix` / `command_contains` / `action`。

审批令牌持久化在 `~/.codingagent/approvals.json`（权限 0600）。

配置保存在 `~/.codingagent/config.json`（权限 0600）。窗口右上角齿轮打开设置。

## 当前能力

| 层 | 已实现 |
|---|---|
| 模型 | 单一 OpenAI 兼容协议（OpenAI / DashScope / xAI / Ollama / 任意网关，填 base_url 即可）、流式、工具调用、重试退避、内置价格表的成本估算 |
| 引擎 | agent 循环、多工具回合、中断、tool_result 配对、用量统计、自动上下文压缩、hooks、并行子代理、后台任务、Worker/Team、定时任务、计划模式、提示缓存、模型降级 |
| 工具 | Read、Write、Edit、Glob、Grep、Bash、WebFetch、WebSearch、TodoWrite、ToolSearch、NotebookEdit、Agent、Skill、AskUserQuestion、Task 系列、Cron 系列、Worker 系列、Team 系列、Git 系列、MemoryRead/Write、Enter/ExitPlanMode、Lsp |
| 安全 | 只读 / 工作区可写 / 全放行三档；本次 / 本会话授权；路径作用域；bash 危险命令识别 |
| 会话 | JSONL 落盘、列表、恢复 |
| 应用 | 工作区切换、项目记忆、斜杠命令、doctor、git diff、技能发现、插件开关、运维面板（SSH/数据库/Redis/ES/Docker） |
| 扩展 | MCP（stdio/HTTP，工具/资源/提示）、Hooks、Skills（含安装/卸载）、Plugins（技能/命令/hooks/工具） |

**尚未实现**：MCP sampling、LSP completion/format、会话共享、打包与自动更新。逐项状态见 [PARITY.md](PARITY.md)。

## 界面

导航栏：工作台 / 会话 / 任务 / Worker / 记忆 / 审批 / 浏览器 / SSH / 数据库 / Redis / ES / Docker / MCP / Skills / 环境 / 用量。

- 工作台：资源管理器（文件树 / Git、新建文件/文件夹、重命名、删除、在 Finder 中显示；选中后通过“…”菜单操作）、可编辑代码区（纯文本、⌘S 保存、⌘P 快速打开）、终端、聊天抽屉
- 顶部文件夹按钮打开系统目录选择器切换工作区；旁边的铅笔图标可手动输入路径
- 聊天抽屉：流式 Markdown、工具卡片、附件（图片/PDF）、`@path` 引用、停止
- 会话：搜索、重命名、删除、分支、回退、导出
- 任务：Todo、后台命令、定时任务
- Worker：状态、重启/终止、Team
- 记忆：记忆条目与 MEMORY.md 索引
- 审批：持久令牌、工具规则、策略规则
- SSH：连接管理 + 远端命令式终端（支持 cd 持久目录、私钥登录）
- 数据库：MySQL / PostgreSQL 库表浏览、表结构、SQL 查询（结果限 200 行）
- Redis：INFO 概览、SCAN 键浏览、值预览、命令执行
- ES：集群健康、索引浏览、Query DSL 查询
- Docker：容器启停/重启/日志/删除、镜像删除（本机或远程 DOCKER_HOST）

权限弹窗支持 本次 / 本会话 / 永久允许 / 拒绝；永久允许会写入审批令牌。

## 运维面板

SSH / 数据库 / Redis / ES 的连接配置保存在 `~/.codingagent/connections.json`（权限 0600，
含密码，勿提交到仓库）。在面板右上角「管理连接」里新建/编辑/删除，支持字段：

- 通用：名称、主机、端口（留空用默认：SSH 22 / MySQL 3306 / PostgreSQL 5432 / Redis 6379 / ES 9200）、用户名、密码
- SSH：私钥路径（如 `~/.ssh/id_rsa`）；首次连接接受主机密钥，已知密钥变更会拒绝
- 数据库：默认数据库；SQL 自动提交，写操作立即生效
- Redis：DB 编号；`FLUSHALL` / `FLUSHDB` 需二次确认
- ES：完整 URL 覆盖、API Key、TLS 证书校验开关

Docker 面板不需要连接配置，直接走 `docker` CLI（需本机安装 Docker）；
可选填 `DOCKER_HOST` 管理远程 daemon。容器/镜像删除均有确认弹窗。

依赖：`paramiko`（SSH）、`pymysql`（MySQL）、`psycopg[binary]`（PostgreSQL）、
`redis`（Redis）；ES 复用 httpx，Docker 复用 CLI，无额外依赖。

## 斜杠命令

`/help` `/status` `/new` `/clear` `/compact` `/cost` `/context` `/memory` `/init`
`/diff` `/commit <msg>` `/branch [list|new|switch]` `/pr [draft|create]` `/issue [n]` `/files` `/doctor`
`/model [alias|id]` `/effort [level]` `/permissions [list|allow|deny|ask|reset <tool>]` `/config`
`/sessions` `/fork [name]` `/rewind <n>` `/resume <id|latest>` `/rename <title>` `/export [path]` `/history [n]`
`/skills [list|show <name>|install <dir>|uninstall <name>]` `/plugin [list|enable|disable]` `/mcp` `/hooks` `/quit`

消息里可以用 `@path` 引用文件，内容会随该轮请求带给模型。

## 扩展配置

### Skills

```
~/.codingagent/skills/<name>/SKILL.md
<工作区>/.codingagent/skills/<name>/SKILL.md
```

```markdown
---
name: review
description: 按项目规范审查改动
---

这里是模型加载后会遵循的完整说明。
```

技能名会出现在系统提示里；模型需要时用 `Skill` 工具加载正文。

### Plugins

```
~/.codingagent/plugins/<name>/plugin.json
```

```json
{"name": "demo", "description": "演示插件", "skills_dir": "skills"}
```

启用后，插件目录下的技能会参与发现。`/plugin enable demo` 持久化到配置。

### Hooks

```
~/.codingagent/hooks.json
<工作区>/.codingagent/hooks.json
```

```json
{
  "PreToolUse": [{"matcher": "Bash", "command": "python3 ./scripts/check_bash.py"}],
  "PostToolUse": ["npm run lint --silent"],
  "UserPromptSubmit": [{"command": "python3 ./scripts/guard_prompt.py"}]
}
```

命令从 stdin 收到一个 JSON 对象，可在 stdout 返回：

```json
{"permissionDecision": "deny", "permissionDecisionReason": "不允许这个操作"}
{"updatedInput": {"command": "改写后的命令"}}
{"additionalContext": "给模型的补充信息"}
```

非零退出码视为拒绝。

### MCP（stdio）

```
~/.codingagent/mcp.json
<工作区>/.codingagent/mcp.json
```

```json
{
  "servers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"],
      "env": {},
      "timeout": 30
    },
    "remote": {
      "url": "https://example.com/mcp",
      "timeout": 30
    }
  }
}
```

启动后工具以 `mcp__<server>__<tool>` 注册；带 `readOnlyHint` 的工具自动放行。
资源与提示通过 `McpListResources` / `McpReadResource` / `McpListPrompts` / `McpGetPrompt` 使用。

### 插件

```json
{
  "name": "demo",
  "description": "演示插件",
  "skills_dir": "skills",
  "commands": {
    "/hello": {"description": "打招呼", "prompt": "请用一句话问候 $ARGUMENTS"}
  },
  "hooks": {
    "PostToolUse": [{"matcher": "Write", "command": "echo ok"}]
  },
  "tools": [
    {
      "name": "echo",
      "description": "回显 JSON",
      "command": "cat",
      "read_only": true,
      "input_schema": {"type": "object", "properties": {"x": {"type": "string"}}}
    }
  ]
}
```

启用后：技能参与发现，命令以 `/<name>` 出现（`$ARGUMENTS` 会被替换），
hooks 合并进 hook 列表，工具以 `plugin__<plugin>__<tool>` 注册并接收 JSON stdin。

### LSP

```
~/.codingagent/lsp.json
<工作区>/.codingagent/lsp.json
```

```json
{
  "servers": {
    "python": {
      "command": "pyright-langserver",
      "args": ["--stdio"],
      "extensions": [".py"]
    }
  }
}
```

`Lsp` 工具支持：诊断、跳转定义、查找引用、悬停、工作区符号。服务器按扩展名懒启动。

### 沙箱

设置里 `sandbox: true` 时，Bash、后台任务和插件工具都通过 macOS `sandbox-exec` 运行：
允许读取，禁止写入工作区外的路径。这是操作系统级的写入屏障，不限制网络；非 macOS 平台会直接拒绝执行并提示。

## 测试

```bash
.venv/bin/python -m pytest -q
```

## 安全边界

- 所有模型给出的路径都会 `resolve()` 后校验是否在工作区内；符号链接逃逸同样会被拒绝。
- Bash 的危险命令识别是**黑名单，不是沙箱**。它拦截 `rm -rf /`、`sudo`、`curl | sh`
  之类的明显写法，但绕过方式是存在的。不要用它跑不可信输入。
- 工具输出会截断（约 30K 字符），避免一次 `cat` 撑爆上下文。

## 分层

```
ui/          L1 界面
app/         L2 应用：配置、工作区、会话编排、命令、诊断
engine/      L3 引擎：循环、会话、压缩、hooks、子代理、MCP
tools/       L4 工具：内置工具 + 预留扩展点
security/    L5 安全：策略、路径作用域、命令审查、脱敏
providers/   模型层：单一 OpenAI 兼容流式接口（base_url / model / api_key）
```

依赖方向严格单向；引擎通过 `EventSink` / `ApprovalSink` 与界面通信，可独立测试。
