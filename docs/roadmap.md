# 开发路线图（2026-11 起）

UI 六模块（活动栏）：Explorer / AI Assistant / Runtime / Browser / Integrations / 设置。
契约先行：每个里程碑后端端点与前端接线成对交付，消灭「后端有、前端假」断层。
打包（.dmg/.exe/签名/自动更新）**已搁置，不在本路线图内**。

## 里程碑

| 里程碑 | 目标 | 粗估（人日） | 状态 |
|---|---|---|---|
| M1 | AI 对话渲染打磨（marked + 样式 + 流式节流 + 思考块） | 1–2 | 已完成 |
| M2 | Explorer 补全：新建/重命名/删除/全局搜索/Git 标记 | 2–3 | 部分完成（Git 标记已接通 2026-11-25；文件增删改与全局搜索待做） |
| M3 | 会话管理闭环：列表/搜索/重命名/删除/导出（分支端点延后） | 2 | 已完成 |
| M4 | Runtime：先任务版终端（SSE 输出），真 PTY 二期评估 | 4–6 | |
| M5 | 运维面板接线：Docker/SSH/DB/Redis/ES（ops 后端现成） | 5–7 | |
| M6 | Integrations：MCP/Skills/Plugins 管理 | 3–4 | |
| M7 | Plan 批准门 / Diff hunk 审阅 / 检查点文件快照 | 4–6 | |
| M8 | 浏览器 Tab / 通知中心 / 杂项（低优，可砍） | 3+ | 部分完成（浏览器 Tab 已接通 2026-11-25；通知中心/杂项待做） |

## 后端任务

- M2（Git 标记）✅ 已完成（2026-11-25）：`app/git_ops.py` 补结构化输出（status_rows/log_rows/diff_text/head_content/stage_paths/commit_staged），
  `GET /api/git/{status,diff,head,log,branches}` + `POST /api/git/{stage,commit,branches,switch}`，
  与斜杠命令共用同一份仓库状态；越界 403、git 报错 400 透传、非仓库 409、任务运行中写分支 409；
  不提供 force/reset/删分支。测试 `tests/test_git_api.py`（11 例）+ `tests/test_git_ops.py`（新增 6 例结构化输出，该文件共 11 例）。
- M2（文件操作，待做）：`POST /api/files/{create,rename,delete}`、`GET /api/files/search`；全部走 resolve_in_workspace，删除二次确认，逐端点测试。
- M3：sessions 的 load/delete/rename/export/search 端点（controller 方法现成，纯包装）。✅ 已完成；分支（fork_session）端点与前端入口延后到 M7 一并做。
- M4：`POST /api/tasks` + SSE `task_output` 事件 + stop；PTY（pty+pyte）二期再定。
- M5：`/api/connections` CRUD（复用 ops/store.py，0600）；Docker/SSH/DB/Redis/ES 操作端点；写操作二次确认 + 审计。
- M6：`/api/mcp`、`/api/skills`、`/api/plugins` 列表与开关。
- M7：`/api/plan/approve`；Diff hunk 接受/拒绝端点（`/api/git/diff` 目前只读，无法按 hunk 落盘）；
  工作区文件快照（tar 入会话目录）+ Git 暂存态，属少数新写模块。
- M8（浏览器 Tab）✅ 已完成（2026-11-25）：`server/browser_fetch.py`（stdlib HTMLParser 提取，
  无新依赖）+ `POST /api/browser/fetch`，2MB/200KB 上限，私有地址绕过系统代理；测试 2 例。

## 前端任务

- M1：气泡 md() → marked（GFM），消毒后插入；补标题/表格/引用/代码样式；rAF 节流消除流式闪烁；thinking 事件折叠块。
- M2：Git 徽标/暂存/提交/分支菜单接真实端点。✅ 已完成（app-live.js 接管 `toggleStage`、`openDiffFor`
  （diff 基线取 HEAD 版本）、`branchMenu`、`Backend.call` 的 `git.*` 分支；启动与回合结束自动刷新状态；
  Live 下非仓库工作区空状态改为真实提示）。右键菜单与全局搜索框仍待接真实端点。
- M3：会话侧栏替换 S.sessions 种子数据。✅ 已完成（真实列表/搜索/恢复/重命名/删除/导出，mock 种子在 Live 下不再渲染）。
- M4：底部终端/任务面板接 SSE 实时滚屏。
- M5：删除 Backend.call 假分支，运维卡片全部真实化。
- M6–M7：扩展开关持久化；Plan 门、Diff hunk、检查点时间线。
- M8：内置浏览器接真实后端。✅ 已完成（本地 iframe 直连、外部页后端抓取渲染、`file:` 走工作区接口、
  发送给 AI 接真实正文；移除硬编码 DOCS_PAGE/本地预览/demo-tag 与收藏、FILE_CONTENT 种子）。

## 横切技术债（穿插）

- 删除 3 个 Flet 旧报错测试（Flet 已弃用，测试文件仍在 git 中，当前用 `--ignore` 跳过；待确认后 `git rm`）。
- 安装 paramiko/redis，清掉 6 个缺依赖测试 error。
- 消灭前端 Mock（2026-11-25 实测基线，详见 ui-contract.md 第 6 节）：
  `demoToast` 假操作 **14 处**、`Backend.call` 假端点 **7 个/8 处**、非空种子数据集合 **13 个**。
  其中 `git.commit`、`model.test` 在 Live 下已改走真实端点，仍会回退 Demo 的假端点剩 **5 个**
  （`docker.action`、`connection.test`、`mcp.restart`、`checkpoint.restore`、`approval.decide`）。
  每对接一个功能就删除对应假分支与假数据；早期「59 处」是按种子条目逐条数的宽口径，
  现统一以这三类可 grep 的结构性残留为准，目标归零。
- URL token → 启动握手换 session 令牌（安全加固，可晚做）。

## 单人排期建议

- 第 1 周：M1 + M3
- 第 2 周：M2 + M4 任务版
- 第 3 周：M5
- 之后：M6 → M7，M8 按需
