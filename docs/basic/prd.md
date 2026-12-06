# 产品逻辑说明

## 问题与目标

面向开发者的本地桌面 Coding Agent：用户用自然语言描述任务，Agent 自主理解、拆解、调用工具完成代码与运维工作，关键动作接受人工审批。产品对标 Claude Code 类 CLI 的能力，但以桌面客户端形态交付（能力等价而非源码等价，完备度事实以根目录 `PARITY.md` 为准）。

- 目标用户：在本地仓库上工作的开发者，以及需要同时排查数据库/缓存/容器/远程主机的研发与测试人员。
- 成功标准：核心 agent 能力（对话循环、工具调用、会话管理、权限审批）与五类运维连接可用；本地服务与数据不出本机，模型请求由用户自配网关。

## 用户故事

- 作为开发者，我希望在选定的工作区里用自然语言让 Agent 读改代码、跑命令、查 Git，并在高危操作前收到审批弹窗。
- 作为开发者，我希望会话可持久化、搜索、分支（fork/rewind）、导出和共享，中断后能恢复上下文。
- 作为开发者，我希望挂载 MCP 服务器、LSP、技能和插件来扩展 Agent 能力，并能用定时任务和后台 Worker 处理长任务。
- 作为运维/测试人员，我希望在同一界面连接 MySQL/PostgreSQL、Redis、ES、Docker 和 SSH 主机，让 Agent 直接查询和排查，同时写操作受到门控。
- 作为安全敏感用户，我希望通过权限模式、规则引擎、沙箱、路径作用域和审批令牌控制 Agent 的行为边界。

## 功能范围

当前版本包含：

- 对话与引擎：agentic 循环、多工具回合、中断、自动上下文压缩、流停滞重试、一次自动恢复、计划模式。
- 工具集（约 50 个）：文件/代码、Bash（同步与后台）、Web 抓取与搜索、Git、Notebook、LSP、Todo、Task/Worker/Team、cron、Memory、Skill、Ask、REPL、MCP 工具与资源。
- 运维连接：SSH、MySQL/PostgreSQL、Redis、Elasticsearch、Docker，含连接配置持久化、脱敏与写操作 `allow_write` 门控；同时以 `Ops*` 工具开放给模型调用。
- 会话：JSONL 落盘、列表/搜索/恢复、重命名、导出 Markdown、fork/rewind、JSONL 共享包导入导出、项目记忆（CLAUDE.md/AGENTS.md 等）。
- 安全：三档权限模式、工具级 allow/deny/ask 规则、策略引擎、路径作用域、macOS 沙箱、Bash 危险命令校验、审批令牌（scope/过期/次数/吊销）、配置脱敏。
- 模型接入：单一 OpenAI 兼容协议、token 预检、指数退避重试、fallback 模型链、静态价格表成本统计、可选提示缓存与遥测。
- 界面桥接：本地 FastAPI 服务（REST + SSE + WebSocket 代理）、pywebview 原生窗口、外部站点原生子窗口、原生文件夹选择器。

明确不包含（截至当前分支）：

- 打包发布与自动更新（.dmg/.exe）、ACP/IDE 桥接（PARITY P8 未建设）。
- MCP OAuth 全流程与通知生命周期、会话健康检查、流中断断线续传。
- PowerShell / RemoteTrigger（依赖 Windows 与远程运行时）、插件市场与更新检查。
- 新 Web 前端尚在从零重写：旧 Flet UI 与 `server/web/` 旧资源已删除，不继承历史实现；本分支无可用界面，后端接口不受影响。

## 验收标准

- `.venv/bin/python -m pytest` 全绿（53 个测试文件、380 个用例，裸跑无需排除项）。
- `codingagent --check` 输出 doctor 诊断且退出码为 0；服务启动后所有 `/api/*` 无令牌返回 401，带令牌可访问。
- 一轮真实对话可完成「发送 → SSE 收到 tool_start/tool_result → 高危工具触发审批 → 决策后继续 → turn_end/idle」完整链路。
- 五类运维连接均可建立、只读查询成功；写操作在未授权时被拒绝，授权后执行并留下可审计结果。
- 会话重启后可从 `~/.codingagent/projects/` 恢复，fork/rewind 产生独立新会话且不污染原会话。
- 前端资源放回 `server/web/` 后，`/` 返回入口页并通过 SSE 驱动完整聊天流程。

## 维护规则

- 每次需求边界、用户故事、验收标准发生变化后，必须检查并更新本文件；与 `PARITY.md` 的状态标注保持一致，冲突时以代码事实为准并回改两处。
