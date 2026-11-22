# Parity with claw-code

目标：**能力等价**，不是源码等价。claw-code 是 CLI，本项目是桌面客户端，
所以命令行专属能力按“桌面端等价物”衡量，标 `—` 的项不适用。

图例：`✅` 等价 · `🟡` 部分 · `❌` 未做 · `—` 不适用

## 模型层

| 能力 | 状态 | 说明 |
|---|---|---|
| Anthropic 流式 / 工具 / thinking / prompt cache | ✅ | 官方 SDK，自适应思考，top-level cache_control |
| OpenAI 兼容（OpenAI / DashScope / Ollama / 网关） | 🟡 | 无统一重试、无能力表 |
| xAI / Kimi 专用 provider | ✅ | OpenAI 兼容 profile（XAI_* / DASHSCOPE_*） |
| 模型别名 | ✅ | Claude + grok / kimi |
| 请求预检 | ✅ | 估算 token 对比上下文窗口 |
| 模型能力表 / 上下文窗口查询 | 🟡 | 静态表，无 Models API |
| 重试与退避 | 🟡 | Anthropic 依赖 SDK；OpenAI 兼容无重试 |
| 成本统计 | ✅ | 按模型价格表估算美元 |
| 提示缓存控制 | 🟡 | 只有自动缓存，无分块放置 |

## 引擎层

| 能力 | 状态 | 说明 |
|---|---|---|
| agent 循环 / 多工具回合 / 中断 | ✅ | |
| tool_use → tool_result 配对 | ✅ | 含中断补齐 |
| 自动上下文压缩 | ✅ | 先裁工具输出，再模型摘要 |
| 子代理 | 🟡 | 只读、可并行（最多 4 个）、单层 |
| 后台任务 | ✅ | 后台 shell、输出缓冲、终止、超时 |
| Task / Worker / Team / cron | ✅ | Task、Worker 状态机/信任/恢复、Team、cron 均已实现 |
| 恢复配方 | ✅ | 7 类场景 + 一次自动恢复 |
| 计划模式（Enter/ExitPlanMode） | ✅ | 计划模式下强制只读，Exit 需用户批准 |
| Hooks | 🟡 | PreToolUse / PostToolUse / UserPromptSubmit / Stop |
| MCP | 🟡 | stdio + HTTP；工具、资源、提示；无 sampling 与通知生命周期 |
| 工具搜索 | ✅ | |
| 会话健康检查 | ❌ | |
| 流中断续传 / stall nudge | ❌ | |

## 工具层

| 工具 | 状态 |
|---|---|
| Bash | 🟡（同步、无后台、无 PowerShell） |
| Read / Write / Edit / Glob / Grep | ✅ |
| WebFetch | ✅ |
| WebSearch | 🟡（DDG 抓取 / Tavily） |
| TodoWrite | ✅ |
| NotebookEdit | ✅ |
| Agent | 🟡（只读子代理） |
| Skill | ✅ |
| ToolSearch | ✅ |
| AskUserQuestion | 🟡（UI 单问题弹窗） |
| Sleep / SendUserMessage / Config / StructuredOutput / REPL | ❌ |

## 安全层

| 能力 | 状态 | 说明 |
|---|---|---|
| 只读 / 工作区可写 / 全放行 | ✅ | |
| 工具级 allow / deny / ask 规则 | ✅ | `/permissions` |
| 审批记忆/令牌 | ✅ | 本次 / 本会话 / 永久令牌（scope、过期、次数、撤销、持久化） |
| 策略规则引擎 | ✅ | 规则优先级、工具匹配、路径前缀、命令包含 |
| 路径作用域 + 符号链接检查 | ✅ | |
| Bash 危险命令识别 | 🟡 | 黑名单，不是沙箱 |
| 沙箱 | 🟡 | macOS `sandbox-exec`：限制工作区外写入，覆盖 Bash/后台任务/插件工具，不限制网络 |
| 日志脱敏 | 🟡 | 仅 config 展示 |

## 会话层

| 能力 | 状态 |
|---|---|
| JSONL 落盘 / 列表 / 恢复 | ✅ |
| 重命名 / 导出 Markdown | ✅ |
| 分支 / rewind | ✅ | 会话 fork 与前 N 条回退 |
| 可写记忆库 | ✅ | MemoryRead/Write + MEMORY.md 索引注入提示 |
| 删除 | ✅ | 存储层 + 会话面板入口 |
| 会话搜索 | ✅ | 会话面板搜索框 |
| 导入 / 共享 | ❌ | |

## 应用层

| 能力 | 状态 | 说明 |
|---|---|---|
| 工作区切换 | ✅ | |
| `@path` 文件引用 | ✅ | 越界/二进制/超大文件有保护 |
| 图片 / PDF 附件 | ✅ | 聊天附件 + provider 多模态块 |
| 项目记忆 CLAUDE.md / CLAW.md / AGENTS.md | 🟡 | 向上找到 git root；无 scoped rules |
| 斜杠命令 | 🟡 | 28 个 vs claw-code ~60 |
| `/model` `/effort` `/permissions` `/config` | ✅ | |
| Git diff / commit | ✅ | |
| Git branch / pr / issue | 🟡 | 分支、PR 草稿、gh 创建、issue 列表；无合并/审阅流 |
| Git 模型工具 | ✅ | Status / Diff / Log / Show / Blame |
| 提示缓存 | ✅ | 可选的磁盘完成缓存（TTL） |
| Provider fallback | ✅ | 失败后按顺序尝试 fallback 模型 |
| doctor | ✅ | |
| 技能 | ✅ | 发现、加载、安装、卸载 |
| 插件 | 🟡 | 技能 + 命令 + hooks + shell 工具；无安装/更新/市场 |
| 遥测 / 输出格式 | 🟡 | 可选 JSONL 遥测；无 CLI 输出格式（桌面端不适用） |
| LSP | 🟡 | 诊断 / 定义 / 引用 / 悬停 / 工作区符号；无补全与 code action |
| ACP / IDE 桥接 | ❌ | |
| 自动更新 | ❌ | |

## 界面层

| 能力 | 状态 |
|---|---|
| 聊天流 / 工具卡片 / 权限弹窗 | ✅ |
| 会话侧栏 / 设置 | ✅ |
| Todo 面板 | ✅ | 任务面板内 |
| Diff 视图 | ✅ | 工作台 Git 变更 diff |
| 会话搜索 / 删除入口 | ✅ |
| 快捷键 / vim 模式 | 🟡 | ⌘S 保存 / ⌘P 快速打开；无 vim 模式 |

## 运维面板

| 能力 | 状态 | 说明 |
|---|---|---|
| SSH | ✅ | paramiko；连接管理、命令式终端、cd 持久目录、私钥登录 |
| 数据库 | ✅ | MySQL（pymysql）/ PostgreSQL（psycopg）；库表浏览、表结构、SQL 查询限 200 行 |
| Redis | ✅ | redis-py；INFO、SCAN 键浏览、值预览、命令执行（FLUSH 需确认） |
| ES | ✅ | httpx REST；集群健康、索引浏览、Query DSL 查询 |
| Docker | ✅ | docker CLI；容器启停/日志/删除、镜像删除、可选 DOCKER_HOST |
| 浏览器 | 🟡 | 地址栏 + 系统浏览器打开；内置渲染待 flet-webview |

## 推进顺序

| 阶段 | 内容 | 状态 |
|---|---|---|
| P1 | 会话工作流、`@` 引用、模型/权限切换、预检 | ✅ 已完成 |
| P2 | 会话删除、附件（图片/PDF）、Diff、Todo、会话搜索 | ✅ 已完成 |
| P3 | 后台 Bash、Task 工具、计划模式 | ✅ 后端完成 |
| P4 | LSP、Git 工作流（branch/pr/issue）、沙箱 | ✅ 后端完成 |
| P5 | MCP HTTP + 资源/提示、插件命令/hooks/工具、技能安装 | ✅ 后端完成 |
| P6 | Worker / Team / cron、并行子代理 | ✅ 已完成 |
| P7 | xAI/Kimi、成本统计、遥测 | ✅ 后端完成 |
| P8 | 打包、自动更新、ACP | |
| P9 | 运维面板（SSH/数据库/Redis/ES/Docker） | ✅ 已完成 |

核心 agent 能力（引擎/工具/安全/模型/主界面）与运维面板已完成。
剩余集中在：打包与自动更新、浏览器内置渲染、OpenAI 兼容层重试、
MCP sampling、LSP 补全、会话导入/共享。
