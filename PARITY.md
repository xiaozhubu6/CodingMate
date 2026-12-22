# 能力完备度

对照同类 CLI Coding Agent 的能力清单，按桌面客户端等价物衡量。标 `—` 的项不适用。

图例：`✅` 等价 · `🟡` 部分 · `❌` 未做 · `—` 不适用

## 模型层

只保留单一 OpenAI 兼容协议：前端/配置只暴露 `base_url`、`model`、`api_key` 三项，
OpenAI / DashScope / xAI / Ollama / 任意网关统一走一个客户端。

| 能力 | 状态 | 说明 |
|---|---|---|
| OpenAI 兼容流式 / 工具 / reasoning_content | ✅ | 单一 OpenAiCompatProvider，网关由 base_url 决定 |
| 连接配置 | ✅ | 仅 base_url / model / api_key；key 留空回退 OPENAI_API_KEY |
| 请求预检 | ✅ | 估算 token 对比上下文窗口（未知模型用保守默认） |
| 重试与退避 | ✅ | 连接期指数退避（429/5xx/连接错误），流中断转 ProviderError |
| 成本统计 | 🟡 | 内置静态价格表；表外模型返回"没有价格表"而非报错 |
| 提示缓存控制 | 🟡 | 只有自动缓存，无分块放置 |
| Anthropic 原生协议 / 模型别名 / 多 profile | — | 已按产品决策移除 |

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
| MCP | 🟡 | stdio + HTTP；工具、资源、提示；配置校验、逐服务器降级、健康检查/重启、sampling 协商、McpAuth；无 OAuth 全流程与通知生命周期 |
| 工具搜索 | ✅ | |
| 会话健康检查 | ❌ | |
| 流中断续传 / stall nudge | 🟡 | stall nudge + 可重试错误同模型退避重试；无断线后续传 |

## 工具层

| 工具 | 状态 |
|---|---|
| Bash | 🟡（同步/后台/超时；六域校验矩阵，非沙箱；无 PowerShell） |
| Read / Write / Edit / Glob / Grep | ✅ |
| WebFetch | ✅ |
| WebSearch | 🟡（DDG 抓取 / Tavily） |
| TodoWrite | ✅ |
| NotebookEdit | ✅ |
| Agent | 🟡（只读子代理） |
| Skill | ✅ |
| ToolSearch | ✅ |
| AskUserQuestion | 🟡（UI 单问题弹窗） |
| Task 工具 | ✅ | Create/Get/List/Output/Stop/Update + RunTaskPacket |
| Sleep / SendUserMessage / Config / StructuredOutput / REPL | ✅ | 进程内 Python REPL |
| McpAuth | ✅ | HTTP 令牌授权 + ping 验证；stdio 不适用 |
| PowerShell / RemoteTrigger | ❌ | 分别依赖 Windows 和远程运行时 |

## 安全层

| 能力 | 状态 | 说明 |
|---|---|---|
| 只读 / 工作区可写 / 全放行 | ✅ | |
| 工具级 allow / deny / ask 规则 | ✅ | `/permissions` |
| 审批记忆/令牌 | ✅ | 本次 / 本会话 / 永久令牌（scope、过期、次数、撤销、持久化） |
| 策略规则引擎 | ✅ | 规则优先级、工具匹配、路径前缀、命令包含 |
| 路径作用域 + 符号链接检查 | ✅ | |
| Bash 危险命令识别 | 🟡 | 六域校验矩阵（只读/git 只读/破坏性/mode/sed/路径），启发式而非沙箱 |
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
| 导入 / 共享 | ✅ | JSONL 可移植共享包，导入换新 id 落到当前工作区 |

## 应用层

| 能力 | 状态 | 说明 |
|---|---|---|
| 工作区切换 | ✅ | |
| `@path` 文件引用 | ✅ | 越界/二进制/超大文件有保护 |
| 图片 / PDF 附件 | ✅ | 聊天附件 + provider 多模态块 |
| 项目记忆 CLAUDE.md / CLAW.md / AGENTS.md | 🟡 | 向上找到 git root；无 scoped rules |
| 斜杠命令 | 🟡 | 当前约 35 个，同类 CLI 通常更多 |
| `/model` `/effort` `/permissions` `/config` | ✅ | |
| Git diff / commit | ✅ | |
| Git branch / pr / issue | 🟡 | 分支、PR 草稿、gh 创建、issue 列表；无合并/审阅流 |
| Git 模型工具 | ✅ | Status / Diff / Log / Show / Blame |
| 提示缓存 | ✅ | 可选的磁盘完成缓存（TTL） |
| Provider fallback | ✅ | 失败后按顺序尝试 fallback 模型 |
| doctor | ✅ | |
| 技能 | ✅ | 发现、加载、安装、卸载 |
| 插件 | 🟡 | 技能 + 命令 + hooks + shell 工具；本地目录/git 安装、卸载、启用禁用；无市场与更新检查 |
| 遥测 / 输出格式 | 🟡 | 可选 JSONL 遥测；无 CLI 输出格式（桌面端不适用） |
| LSP | 🟡 | 诊断 / 定义 / 引用 / 悬停 / 工作区符号 / 补全 / 格式化建议 / code action；不直接落盘编辑 |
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
| 浏览器 | 🟡 | pywebview 原生子窗口可打开外部站点；Agent 操控页面走本机 Ego Lite / `ego-browser`，不内置 Chromium |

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
| P8 | 打包、自动更新、ACP | 🟡 macOS `.app` / `.dmg` 已可构建；自动更新、Windows 包、ACP 未做 |
| P9 | 运维面板（SSH/数据库/Redis/ES/Docker） | ✅ 已完成 |

核心 agent 能力（引擎/工具/安全/模型/主界面）与运维面板已完成。
工具层已补齐 TaskUpdate、RunTaskPacket、Sleep、SendUserMessage、Config、
StructuredOutput、REPL、McpAuth；深度补齐了 Bash 六域校验、MCP 生命周期与
sampling、LSP 补全/格式化/code action、OpenAI 兼容重试、插件安装卸载、
会话共享导入、流停滞 nudge 与同模型重试。
剩余集中在：自动更新与 Windows 打包、MCP 通知生命周期与 OAuth 全流程、
ACP/IDE 桥接、PowerShell/RemoteTrigger（平台相关）。Ego Lite 作为本机伴随浏览器，不打进 CodingMate 安装包。
