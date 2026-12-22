# 前端开发规范

## 适用范围

本文约束 CodingMate 的 Web 前端。当前实现是 `web/` 下的 Vue 3 工程。本文只规定**必须遵守的后端契约与部署约束**。

## 部署形态

- 前端构建产物为纯静态文件，放入 `src/codingagent/server/web/`，入口文件名必须是 `index.html`（后端 [api.py](../../src/codingagent/server/api.py) 静态路由的唯一硬约定）。
- 同源托管：后端只绑 `127.0.0.1` 随机端口，不允许引入独立前端服务；本地无构建链要求，构建过程与工具链由前端项目自定，最终只需把产物落到该目录。
- 资源缺失时 `GET /` 返回 404「前端未安装」，后端其余接口不受影响。
- HTML/JS/CSS 响应带 `Cache-Control: no-store`，静态资源用相对路径引用，不要依赖长效缓存。
- 外部站点禁止 iframe 嵌入（X-Frame-Options/CSP），需要打开外部页面时走后端原生子窗口接口。

## 后端契约

### 鉴权

- 入口 URL 带 `?token=<一次性令牌>`，前端取出后后续所有请求用 `X-API-Token` 头（或 `Authorization: Bearer`）提交。
- 令牌不匹配返回 401；收到 401 应停止请求并提示重启应用，前端不做登录页。
- CORS 只放行 `http://127.0.0.1` 与 `http://localhost`。

### 实时数据：SSE 是唯一实时通道

- `GET /api/events` 建立 SSE，不允许轮询引擎状态；REST 只承担用户动作。
- 事件类型（每条带服务端 `ts`）：

| 事件 | 渲染职责 |
|---|---|
| `turn_start` / `idle` | 进入/退出运行态，控制输入与中断按钮 |
| `text` / `thinking` | 正文流式输出 / 思考过程 |
| `tool_start` | 生成工具卡片（含 id、name、args） |
| `tool_result` | 按 id 回填结果，`is_error` 走错误样式 |
| `approval` | 弹审批弹窗 |
| `approval_decided` | 关闭对应审批弹窗 |
| `usage` | 更新 token 与成本 |
| `notice` | 轻提示 |
| `turn_end` | 回合摘要、结束加载态 |
| `error` | 展示可理解错误，不丢历史消息 |

- SSE 断线需自动重连，重连后调 `GET /api/state` 与 `GET /api/runtime` 重新校准（服务端不做断线续传）。
- 初始启动状态不依赖任何页面注入：加载后主动拉 `GET /api/state`（工作区、权限模式、沙箱、运行态、会话 id）与 `GET /api/model`（模型、key 是否已配置、base_url、effort）。

### 对话与审批

- 发消息 `POST /api/send`（可带附件 id 列表）；同一时刻只允许一个 turn，运行中重复发送返回 **409**，前端必须禁用输入或显式提示。
- 中断统一 `POST /api/stop`；空消息返回 400，过期附件 id 返回 400「附件已过期」。
- 审批是同步阻塞语义：引擎线程在服务端排队等待，**10 分钟无决策自动 deny**；弹窗需展示未决倒计时语义，并能处理「到达时已被自动决定」的情况。决策回传 `POST /api/approvals/{id}/decide`。
- 附件上传走 `POST /api/attach`，拿到 id 后再随 `/api/send` 提交。

### 本地能力边界（浏览器 API 做不到的事）

- 选工作区目录：调 `POST /api/workspace/pick` 由后端弹原生对话框返回绝对路径，不要用 web 目录选择 API 猜路径。
- 打开外部链接：先查 `GET /api/browser/native` 判断是否桌面窗口模式；是则 `POST /api/browser/open` 开原生子窗口（同 URL 重复打开聚焦旧窗口），否则回退系统浏览器。
- 文件下载（会话导出等）用普通浏览器下载行为即可，pywebview 外壳已开启下载支持。

### 异常与空状态

- 401（令牌失效）、409（忙）、400（参数/附件）、500 与网络中断都要有明确界面，不允许静默失败。
- 会话列表、运维连接、搜索结果等空数据场景需要空状态设计。

## 界面分区建议

按后端路由域组织界面，不强制布局：聊天主区（对话流/工具卡片/审批）、会话侧栏、文件与 Git 工作台、任务面板（Todo/Task/Worker/cron，数据源 `/api/runtime`）、运维面板（SSH/数据库/Redis/ES/Docker 五类连接）、设置（模型/权限/沙箱/插件）。

## 维护规则

- 每次新增界面模式、组件规范或交互规则后，必须检查并更新本文件。
- 后端新增路由或 SSE 事件时，先更新 [backend-structure.md](backend-structure.md) 的契约，再落实本文件的渲染约定。
- 本文只写契约，不绑定任何框架或库；选型确定后可在前端项目内另写组件规范，不回写本文件。
