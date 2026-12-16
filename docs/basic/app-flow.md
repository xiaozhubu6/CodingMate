# 产品流程说明

## 启动方式

| 方式 | 命令 / 操作 | 界面 |
|---|---|---|
| 开发 · 浏览器 | `.venv/bin/codingagent --ui web --workspace .` | 系统浏览器打开带 `token` 的 URL |
| 开发 · 桌面 | `.venv/bin/codingagent --ui desktop --workspace .` | pywebview 原生窗口 |
| 安装包 | `open -a CodingMate` 或双击 App | 原生窗口（打包入口固定 desktop） |
| 打 DMG | `./scripts/build_dmg.sh` | 产出 `dist/CodingMate.app` 与 `.dmg` |

完整安装与打包说明见根目录 [README.md](../../README.md) 与 [packaging/README.md](../../packaging/README.md)。

## 核心流程

```
用户启动 codingagent / CodingMate.app
  → Settings 加载（~/.codingagent/config.json）
  → AgentController 构建引擎、发现技能、启动 MCP、注册插件工具
  → 本地 FastAPI 在 127.0.0.1 随机端口起服务，生成一次性 token
  → pywebview 原生窗口打开 http://127.0.0.1:<port>/?token=<token>
     （无 pywebview 时回退系统浏览器；前端资源缺失时 / 返回 404）
  → 用户在工作区内对话，Agent 循环执行直至任务完成或中断
```

一次对话 turn 的内部流程：

1. 前端 `POST /api/send`（可带附件）→ `ServerBridge.start_turn` 起后台线程；已有 turn 在跑时返回 409。
2. `AgentController.send` 进入引擎循环：模型流式输出 → 工具调用经安全层判定（放行 / 拒绝 / 审批）→ 结果回灌 → 直到模型结束回合。
3. 所有事件经 `HttpEventSink` 广播到 SSE 订阅者：`turn_start`、`text`、`thinking`、`tool_start`、`tool_result`、`usage`、`notice`、`turn_end`、`idle`、`error`。
4. 需要审批时 `HttpApproval` 把 `approval` 事件推给前端，引擎线程阻塞在队列上，前端 `POST /api/approvals/{id}/decide` 放行；10 分钟无响应自动 deny。
5. turn 结束（含异常）后广播 `idle`，清理未决审批队列，释放运行锁。

## 用户路径

- **首次配置**：启动 → 设置中填写 `base_url` / `model` / `api_key`（或用 `OPENAI_API_KEY` 环境变量）→ `POST /api/model/test` 验证连通 → 选择工作区（原生对话框或路径输入）。
- **日常编码**：输入任务（可用 `@path` 引用文件、上传图片/PDF 附件）→ 观察工具卡片 → 对审批弹窗选择允许/拒绝（可借审批令牌记住授权）→ 在 Git 面板查看 diff 并提交。
- **会话管理**：侧栏新建/搜索/重命名/删除会话；从历史会话 fork 分支或 rewind 回退；导出 Markdown 或共享 JSONL 包。
- **运维排查**：在运维面板新建连接（SSH/数据库/Redis/ES/Docker）→ 浏览资源与只读查询 → 需要写操作时显式授权；Agent 也可通过 `Ops*` 工具在对话中直接操作。
- **扩展能力**：安装技能/插件、配置 MCP 服务器（`/mcp` 查看健康、重启）、创建 cron 定时任务或 Worker 后台任务。
- **中断与停止**：`POST /api/stop` 触发取消事件，引擎在安全点中断并补齐 tool_result 配对；后台任务可用 `/api/tasks/{id}/stop`、Worker 用 restart/terminate 单独管控。

## 状态变化

- **运行态**：`bridge.running` 单 turn 锁，取值空闲 / 运行中；`GET /api/runtime` 汇总任务、Worker、cron 状态。
- **权限态**：三档权限模式（只读 / 工作区可写 / 全放行）+ 规则引擎 + 可选沙箱，运行期可通过 `/api/permission-mode`、`/api/sandbox` 切换。
- **审批态**：待决（引擎阻塞，最长 10 分钟）→ 允许/拒绝/超时 deny；令牌态含生效 scope、过期时间、剩余次数与吊销。
- **会话态**：活动会话每轮落盘 JSONL；fork/rewind 生成新 id 的独立会话；删除同时清理存储记录。
- **异常与恢复**：模型请求错误按 429/5xx/连接错误指数退避重试，流中断转 ProviderError 并尝试同模型重试；引擎具备 7 类场景的恢复配方与一次自动恢复；turn 内未捕获异常经 `error` 事件送达前端且不杀服务；SSE 订阅队列满时丢弃最旧事件，保证引擎线程不被慢连接阻塞。
- **连接态**：运维会话懒加载建立，登记到活动表，应用退出时 `close_all()` 统一释放；单个 MCP 服务器故障逐服务器降级，不影响其余工具。

## 维护规则

- 每次用户流程、页面跳转、任务状态或异常处理发生变化后，必须检查并更新本文件。
- 新增 SSE 事件类型或审批语义时，同步更新本文件的事件清单与 [backend-structure.md](backend-structure.md) 的 API 接入面。
