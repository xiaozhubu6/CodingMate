# 前后端能力对齐与去 Demo 化开发方案

> 配套文档：`ui-contract.md`（架构契约）。本文只回答一个问题：
> 应用里哪些是真的、哪些是原型假数据，以及按什么顺序把假的变真、把无用的删掉。
> 统计基准：2026-11-25 代码，后端 322 个单测通过（引用已废弃 `codingagent.ui` 的 3 个陈旧测试
> 与 redis/ssh 缺依赖测试不计入，见第 5 节阶段 0）。

## 1. 为什么"看起来很多是假的"——根因

前端不是从零写的，而是把一个**纯演示原型 `index.html`（3747 行，内置 18 处「Demo 模拟」前缀/`demo-tag`
徽标与静态假数据）**用一个 1432 行的适配层 `app-live.js` 局部"接活"。接活方式是 monkey-patch 原型的全局渲染函数：

- 带 `?token=` 启动时 `app-live.js` 生效（Live 模式）；无 token 时整个文件 no-op，页面是纯 Demo。
- 适配层已接管 18 个原型符号：`renderSidebar`、`renderSettingsTab`、`renderIntegrationsTab`（仅模型分类）、
  `renderFileTab`、`renderTabView`（仅 preview 分流）、`renderBrowserTab`、`renderOutputPanel`、
  `toggleStage`、`openDiffFor`、`branchMenu`、`Backend.call`（仅 `git.*`）等，
  完整清单见 `ui-contract.md` 第 6 节；未被接管的渲染器仍读静态 `S`。
- 原型里其余所有 Tab 仍读取内置静态对象 `S`（假 problems、假连接、假 review 结论；
  假 git 历史与假 git 改动列表已于 2026-11-25 接活），
  并通过一个不存在的 `Backend.call(...)` 走假成功流程。这类假调用共 8 处、7 种端点。

结论：**假的不是后端，后端能力大多真实且有测试；假的是"后端能力没有 HTTP 端点，前端够不着，
于是原型继续显示静态数据"。** 这是一个接口断层问题，不是能力缺失问题。

## 2. 后端真实能力盘点（进程内已实现、有单测）

| 域 | 模块 | 真实能力 | 是否已有 HTTP 端点 |
|---|---|---|---|
| 对话引擎 | engine/loop, session | agent 循环、工具配对、压缩、中断、SSE 全事件 | 有（send/stop/events/state） |
| 文件 | tools/files, server/api | 树、读、写 | 有（files/tree、files/content） |
| 模型配置 | providers, settings | 单一 OpenAI 兼容，base_url/model/api_key | 有（model 三个端点） |
| 权限 | security/policy | 三级模式、审批队列 | 有（permission-mode、approvals） |
| 沙箱 | security/sandbox | macOS sandbox-exec 工作区外写屏障，Bash/任务/插件共用 | 有（GET/POST /api/sandbox，2026-11-25 接通） |
| 工作区 | app/workspace | 切换、原生目录选择 | 有（workspace、workspace/pick） |
| 会话 | engine/session | JSONL、fork、rewind、share/import、搜索 | 大部分有（列表/搜索/详情/load/重命名/删除/导出，2026-11-25 接通；fork/rewind 端点仍缺） |
| Git | app/git_ops, tools/git | status/diff/log/head、branch、stage、commit、switch | 有（9 个 `/api/git/*`，2026-11-25 接通） |
| 内置浏览器 | server/browser_fetch.py | 本地 iframe 预览；外部页后端 httpx 抓取 + 正文提取（2MB 上限） | 有（`/api/browser/fetch`，2026-11-25 接通） |
| 技能/插件 | app/skills, app/plugins | 发现、安装、卸载、启用、hooks | 无 |
| 后台任务 | engine/tasks | 起停、输出、TaskUpdate、RunTaskPacket | 无 |
| Worker/Team/Cron | engine/workers, cron | 状态机、恢复配方、定时任务 | 无 |
| 记忆 | engine/memory_store | 可写记忆、MEMORY.md 索引 | 无 |
| MCP | engine/mcp_client | 双传输、健康检查、重启、资源/提示/sampling | 无 |
| LSP | engine/lsp_client | 诊断/定义/引用/悬停/符号/补全/格式化/code action | 无 |
| 成本/遥测 | app/costs, telemetry | 美元估算、脱敏 JSONL | 无（成本仅随 SSE usage 事件下发） |
| 运维 SSH | app/ops/ssh | paramiko 连接、命令、cd 持久 | 无 |
| 运维数据库 | app/ops/database | MySQL/PG、库表、结构、限 200 行查询 | 无 |
| 运维 Redis | app/ops/redis | INFO、SCAN、值预览、命令执行 | 无 |
| 运维 ES | app/ops/es | 健康、索引、Query DSL | 无 |
| 运维 Docker | app/ops/docker | 容器/镜像、日志、启停删除 | 无 |
| 连接管理 | app/ops/store | ConnectionProfile 持久化增删改查 | 无 |

一句话：**对话主链路、文件、模型、权限、沙箱、工作区、会话、Git、内置浏览器已对前端开口；
其余 13 个能力域（技能/插件、后台任务、Worker/Cron、记忆、MCP、LSP、成本、五类运维目标、连接管理）仍没有端点。**

## 3. 前端面板三类状态盘点

### 3.1 已接活（真实后端）

聊天流与工具卡片、审批弹窗、文件树/文件编辑/预览、模型与 Key 设置、权限模式切换、
macOS 沙箱开关（设置页，真实落盘 + 运行态即时生效，平台不支持时置灰）、
会话管理全套（侧栏列表/防抖搜索/恢复历史消息/重命名/删除/Markdown 导出，回合结束自动刷新）、
Git Source Control（真实改动列表/暂存/提交 hash/分支切换）、
内置浏览器（本地真实 iframe + 外部页 `/api/browser/fetch` 真抓取，收藏种子 Live 启动清空）、
工作区切换。这些走 `app-live.js` 的真实 `fetch` 和 SSE。

### 3.2 半接活（UI 存在，数据是静态或断的）

| 面板 | 现状 | 缺什么 |
|---|---|---|
| 集成页 MCP/插件/技能分类 | 渲染空数组或假卡片 | 对应 GET 端点 + 安装/启用操作 |
| 模型成本显示 | 只吃 SSE 实时 usage | 累计成本、历史用量端点 |

> 会话侧栏已于 2026-11-25 整体接活（恢复/搜索/重命名/删除/导出），移出本表。

### 3.3 纯 Demo（静态假数据或假 Backend.call），需要二选一：接活或删除

| 面板/元素 | 假数据来源 | 后端是否有能力支撑 | 处置 |
|---|---|---|---|
| Review 代码评审 Tab | `S.review`（63 处引用，假评审结论） | 无独立评审引擎，可由 agent 回合产出 | 改造为"发起一次评审 agent 任务"，否则删除入口 |
| Diff/Changes 工作台 | ~~`S.git.changes/history` 假 git 数据~~ 已接活（2026-11-25：改动/暂存/历史/分支来自 `GET /api/git/status`，diff 基线取 HEAD 版本） | 有 git_ops + 9 个 `/api/git/*` | 已完成；hunk 级接受/拒绝仍缺（只读 diff，落盘归 roadmap M7） |
| Problems 面板 | `S.problems` 假 LSP 诊断 | 有 lsp_client | 接活 |
| Checkpoints 检查点 | `S.checkpoints` + 假 checkpoint.restore | 有 session fork/rewind | 映射到 rewind 接活 |
| Docker Tab | 假容器 + 假 docker.action | 有 ops/docker | 接活 |
| Runtime/终端/任务 | `S.tasks/terminals` 空壳 + 假数据 | 有 engine/tasks | 接后台任务，终端模拟器单列评估 |
| Integrations 基础设施/数据库分类 | `S.connections` 假连接 | 有 ops 全套 + ConnectionStore | 接活（运维面板差异化卖点，优先） |
| Parity Tab | 静态 Roadmap 文案 | 无 | 删除（开发文档不该出现在产品里） |
| Browser Tab | ~~书签 + 系统浏览器~~ 已接活：本地 iframe 真实预览，外部页走 `/api/browser/fetch` 抓取正文 | server/browser_fetch.py | 已完成（2026-11-25）；浏览器式交互（点击/表单/登录态）不支持，不在规划内 |
| Doc Tab | 假文档列表 | 无 | 删除或改为打开工作区 README |
| 首次启动向导 | 假 provider 选择、假 model.test | Live 模式已隐藏 | 从原型中物理移除 |
| 8 处 Backend.call（7 种端点） | model.test/mcp.restart/git.commit/docker.action/connection.test/checkpoint.restore/approval.decide | `git.commit`、`model.test` 已真实（2026-11-25），其余 5 个后端有能力但缺端点 | 剩 5 个逐个替换为真实 fetch 或删除 |

## 4. 缺失 HTTP 端点规划（按域）

统一约定：全部挂 `/api/` 前缀、复用现有 `require_token` 鉴权与 `bridge.running` 锁；
写操作经 controller 落到既有 app/engine 函数，不在路由层写业务逻辑。

- 会话：✅ 已交付 8 个（2026-11-25）——`POST/GET /api/sessions`（新建/列表）、`GET /api/sessions/search`、
  `GET /api/sessions/{id}`、`POST /api/sessions/{id}/load`、`/rename`（落地为 POST，非规划里的 PUT）、
  `/delete`、`GET /api/sessions/{id}/export`。
  仍缺：`POST /api/sessions/{id}/fork`、`POST /api/sessions/{id}/rewind`、`GET /api/sessions/{id}/share`、
  `POST /api/sessions/import`（rewind 是检查点接活的前置，归 roadmap M7）
- Git：✅ 已交付 9 个（2026-11-25）——`GET /api/git/status`、`GET /api/git/diff`、
  `GET /api/git/head`、`GET /api/git/log`、`GET /api/git/branches`、
  `POST /api/git/stage`、`POST /api/git/commit`、`POST /api/git/branches`、`POST /api/git/switch`。
  规划里的 `POST /api/git/branch` 落地为 `POST /api/git/branches`（body `{name, checkout}`），
  另加 `head`（diff 基线）与 `stage`（暂存/取消暂存）两个。
- 任务：`GET /api/tasks`、`GET /api/tasks/{id}/output`、`POST /api/tasks/{id}/stop`
- Worker/Cron：`GET /api/workers`、`GET /api/cron`、`POST /api/cron`、`DELETE /api/cron/{id}`
- 记忆：`GET /api/memory`、`POST /api/memory`
- 技能/插件：`GET /api/skills`、`POST /api/skills/install`、`GET /api/plugins`、
  `POST /api/plugins/{name}/enable`、`POST /api/plugins/install`
- MCP：`GET /api/mcp`（含 healthcheck）、`POST /api/mcp/{name}/restart`
- LSP：`GET /api/lsp/diagnostics?path=`
- 运维连接：`GET/POST/PUT/DELETE /api/ops/connections`、
  `POST /api/ops/ssh/exec`、`POST /api/ops/db/query`、`POST /api/ops/redis/exec`、
  `POST /api/ops/es/search`、`GET /api/ops/docker/containers`、`POST /api/ops/docker/{name}/{action}`
- 成本：`GET /api/usage/cost`

## 5. 分阶段开发方案

排序原则：先补"写项目主链路"上的断层，再做差异化卖点，最后清理或降级边缘面板。
每个阶段都要求后端端点 + 前端接管 + 测试一起交付，不允许只做一半。

### 阶段 0：测试卫生与基线（0.5 天）

- 删除引用已废弃 `codingagent.ui` 的 3 个陈旧测试；redis/ssh 测试加 `pytest.importorskip`。
- 目标：裸跑 `pytest` 全绿，CI 有干净基线。
- 验收：一条命令跑通全部可运行测试，无 collection error。

### 阶段 1：写项目主链路闭环（2-3 天，最高优先级）

> 进度（2026-11-25）：Git 九端点 + 会话恢复/搜索/重命名/删除/导出已完成并接活；
> LSP 诊断端点与 Problems 面板仍待做。

目标：在应用内不借助外部终端就能完成"改代码-看 diff-看问题-提交"。

- 后端：Git 九端点 ✅（2026-11-25）、会话历史恢复/搜索/重命名/删除/导出端点 ✅（2026-11-25）、
  LSP 诊断端点待做。
- 前端：Diff/Changes 工作台吃真实 git 数据 ✅（改动列表、HEAD 基线 diff、暂存、提交 hash、分支菜单）；
  会话侧栏接历史列表/搜索/恢复 ✅；`S.git` 在 Live 下已被 `/api/git/status` 覆盖、
  非仓库时空状态改为真实提示；Problems 面板接 LSP 与 `S.problems` 假数据清理待做。
- 测试：每个端点一个 FastAPI TestClient 用例（参照现有 test_server_bridge.py）。
  Git 侧已交付 `tests/test_git_api.py`（11 例，含越界 403、非仓库 409、空暂存区 400、运行中改分支 409）
  与 `tests/test_git_ops.py` 新增 6 例结构化输出用例。
- 验收：在一个真实 git 仓库里改文件，Diff 面板显示真实变更，提交后历史刷新 ✅（已达成）；
  Problems 显示语言服务器真实诊断（待做）。

### 阶段 2：后台任务与检查点（1-2 天）

- 后端：任务三端点 + cron 列表/增删端点；checkpoint 映射到 session rewind。
- 前端：Runtime 面板接真实任务列表/输出/终止；Checkpoints 按钮调 rewind；
  删掉假 checkpoint.restore。
- 验收：前端起一个 `pytest` 后台任务，能看实时输出、能终止；rewind 后会话消息回退。

### 阶段 3：运维面板接活（3-4 天，差异化卖点）

这是 claw-code 没有、本项目独有的部分，值得做成亮点。

- 后端：ConnectionStore 五端点 + 五类目标的执行端点（SSH/DB/Redis/ES/Docker）。
- 前端：集成页基础设施/数据库分类用真实 ConnectionProfile；
  Docker Tab 接真实容器列表和操作；复用现有 ops 单测覆盖的服务层。
- 安全：所有运维写操作复用审批队列；SQL/命令执行结果保留 200 行上限。
- 验收：配置一个本地 Docker/数据库连接，前端能浏览并执行只读操作，危险操作弹审批。

### 阶段 4：扩展生态接活（2 天）

- 后端：MCP 健康/重启、技能插件列表/安装/启用、记忆读写端点。
- 前端：集成页三个分类接真实数据，替换假卡片和假 mcp.restart。
- 验收：装一个本地 MCP 服务器，前端显示 healthy，能重启；技能安装后出现在列表。

### 阶段 5：边缘面板裁剪与成本（1-2 天）

- Parity、Doc、首次启动向导：物理删除或降级为真实的简单实现。
- Browser 内置假壳已拆除（2026-11-25，见 3.3 表），本项不再适用。
- Review Tab：改为向当前会话发送一条评审指令（复用 agent），不做独立引擎。
- 成本：开 usage/cost 端点，替换静态 tokensUsed。
- 验收：全局搜索 `Backend.call`、`demoToast`、`S.providers` 等原型残留为零（或仅剩明确标注的静态资源）。

### 阶段 6：工程化收尾（2-3 天）

- GitHub Actions：pytest + 语法检查；PyInstaller 打 macOS app。
- 把 index.html 中已接活面板的静态种子数据逐步迁出，最终让无 token 模式直接提示"请从应用启动"，
  不再呈现可误导的 Demo。

## 6. 明确不做的事

- 不做内置终端模拟器（xterm.js 级）：后台任务输出已覆盖 90% 场景，真要交互式终端另立项目评估。
- 不做独立代码评审引擎：Review 复用 agent 回合。
- 不为纯展示原型补后端：Parity/Roadmap 类面板直接删。
- 不在路由层写业务：所有端点只做参数校验和转发，逻辑留在 app/engine，保证现有单测仍是主验证手段。

## 7. 总体验收标准

1. Live 模式下不存在任何能点击却返回假成功的按钮；每个面板的数据都能追溯到一个真实端点。
2. `grep -r "Backend.call" server/web/` 为零；Demo 标记只出现在明确的无 token 提示页。
3. 新增端点的 TestClient 覆盖率不低于现有端点；全套测试保持绿。
4. 一个新用户在不读源码的情况下，能仅凭 UI 完成：建/改项目、跑测试、看诊断、提交、
   配一个运维连接并查询。

## 8. 工作量与风险

- 净工作量约 12-17 个工作日，阶段 1 和阶段 3 占一半，也是价值最高的两段。
- 主要风险在前端：index.html 是 3747 行单文件原型，函数耦合全局 `S`。
  建议每接管一个面板就把对应静态数据删除，避免长期双轨；
  当接活面板超过一半时，评估将 app-live.js 的接管逻辑沉淀为独立模块，而非继续 monkey-patch。
- 后端风险低：所有待开端点的服务层都已存在且有单测，本质是"加一层 HTTP 适配器"，
  与现有 server/api.py 的做法完全一致。
