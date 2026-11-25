# 开发路线图（2026-11 起）

UI 六模块（活动栏）：Explorer / AI Assistant / Runtime / Browser / Integrations / 设置。
契约先行：每个里程碑后端端点与前端接线成对交付，消灭「后端有、前端假」断层。
打包（.dmg/.exe/签名/自动更新）**已搁置，不在本路线图内**。

## 里程碑

| 里程碑 | 目标 | 粗估（人日） | 状态 |
|---|---|---|---|
| M1 | AI 对话渲染打磨（marked + 样式 + 流式节流 + 思考块） | 1–2 | 已完成 |
| M2 | Explorer 补全：新建/重命名/删除/全局搜索/Git 标记 | 2–3 | |
| M3 | 会话管理闭环：列表/搜索/重命名/删除/导出（分支端点延后） | 2 | 已完成 |
| M4 | Runtime：先任务版终端（SSE 输出），真 PTY 二期评估 | 4–6 | |
| M5 | 运维面板接线：Docker/SSH/DB/Redis/ES（ops 后端现成） | 5–7 | |
| M6 | Integrations：MCP/Skills/Plugins 管理 | 3–4 | |
| M7 | Plan 批准门 / Diff hunk 审阅 / 检查点文件快照 | 4–6 | |
| M8 | 浏览器 Tab / 通知中心 / 杂项（低优，可砍） | 3+ | |

## 后端任务

- M2：`POST /api/files/{create,rename,delete}`、`GET /api/files/search`、`GET /api/git/status`；全部走 resolve_in_workspace，删除二次确认，逐端点测试。
- M3：sessions 的 load/delete/rename/export/search 端点（controller 方法现成，纯包装）。✅ 已完成；分支（fork_session）端点与前端入口延后到 M7 一并做。
- M4：`POST /api/tasks` + SSE `task_output` 事件 + stop；PTY（pty+pyte）二期再定。
- M5：`/api/connections` CRUD（复用 ops/store.py，0600）；Docker/SSH/DB/Redis/ES 操作端点；写操作二次确认 + 审计。
- M6：`/api/mcp`、`/api/skills`、`/api/plugins` 列表与开关。
- M7：`/api/plan/approve`；工作区文件快照（tar 入会话目录）+ Git 暂存态，属少数新写模块。

## 前端任务

- M1：气泡 md() → marked（GFM），消毒后插入；补标题/表格/引用/代码样式；rAF 节流消除流式闪烁；thinking 事件折叠块。
- M2：右键菜单/搜索框/Git 徽标接真实端点。
- M3：会话侧栏替换 S.sessions 种子数据。✅ 已完成（真实列表/搜索/恢复/重命名/删除/导出，mock 种子在 Live 下不再渲染）。
- M4：底部终端/任务面板接 SSE 实时滚屏。
- M5：删除 Backend.call 假分支，运维卡片全部真实化。
- M6–M7：扩展开关持久化；Plan 门、Diff hunk、检查点时间线。

## 横切技术债（穿插）

- 删除 3 个 Flet 旧报错测试（Flet 已弃用，测试文件仍在 git 中，当前用 `--ignore` 跳过；待确认后 `git rm`）。
- 安装 paramiko/redis，清掉 6 个缺依赖测试 error。
- 消灭前端 Mock（2026-11-25 实测基线，详见 ui-contract.md 第 6 节）：
  `demoToast` 假操作 **14 处**、`Backend.call` 假端点 **7 个/8 处**、非空种子数据集合 **13 个**。
  每对接一个功能就删除对应假分支与假数据；早期「59 处」是按种子条目逐条数的宽口径，
  现统一以这三类可 grep 的结构性残留为准，目标归零。
- URL token → 启动握手换 session 令牌（安全加固，可晚做）。

## 单人排期建议

- 第 1 周：M1 + M3
- 第 2 周：M2 + M4 任务版
- 第 3 周：M5
- 之后：M6 → M7，M8 按需
