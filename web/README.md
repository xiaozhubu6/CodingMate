# CodingMate · Web 前端

Vue 3 + TypeScript + Vite + Tailwind CSS。构建产物是纯静态文件，直接输出到后端静态目录 `src/codingagent/server/web/`，由 FastAPI 同源托管，后端零改动。

## 开发

```bash
npm install
npm run dev      # 5173 端口，/api、/ws 代理到 127.0.0.1:8765 的后端
npm run build    # 类型检查 + 构建，产物落到 ../src/codingagent/server/web/
npm run test     # vitest 纯函数单测（历史回放映射等）
npm run preview
```

带真实后端联调时，先启动 codingagent 服务，再用其入口 URL 上的 `?token=` 访问；开发代理默认指向 8765 端口，若后端端口不同，调整 `vite.config.ts` 的 proxy target。

## 结构

```
src/
├── lib/
│   ├── api.ts      # REST 客户端：X-API-Token 鉴权、401 处理
│   ├── sse.ts      # EventSource 封装：自动重连，重连后触发状态校准
│   └── types.ts    # 与后端 SSE/REST 契约对应的类型
├── stores/app.ts   # 响应式状态：12 类 SSE 事件归并为聊天条目、会话、运行态
├── components/
│   ├── TopBar.vue          # 项目名/模型/权限/SSE 状态
│   ├── SessionSidebar.vue  # 会话列表、搜索、新建/fork/删除
│   ├── ChatStream.vue      # 聊天流、输入区、上下文/用量、底部命令输出
│   ├── MarkdownText.vue    # 模型输出 markdown 渲染（先转义防注入，再 marked 解析）
│   ├── ToolCard.vue        # 工具调用卡（默认折叠）
│   ├── ApprovalCard.vue    # 审批卡（once/session/always/deny）
│   ├── WorkPanel.vue       # 右侧 Diff / 文件树
│   ├── CommandOutput.vue   # 底部命令输出，默认收起
│   ├── SettingsModal.vue   # 设置弹窗
│   ├── ModelProfilesPanel.vue # 多模型档案
│   ├── ModelPanel.vue      # 当前模型参数/网关/key
│   ├── McpPanel.vue        # MCP 服务列表与健康状态
│   ├── SkillsPanel.vue     # 技能列表与安装
│   ├── ConnectionsPanel.vue # 运维连接
│   ├── ConnectionForm.vue  # 连接表单
│   ├── PermissionsPanel.vue # 三档权限模式 + macOS 沙箱开关
│   └── StatusBar.vue       # 运行态/SSE/token/沙箱
├── stores/
│   ├── app.ts              # 聊天/会话/运行态，SSE 事件归并
│   ├── projects.ts         # 多项目文件夹与会话列表
│   ├── layout.ts           # 左右栏宽度、终端高度与收起状态
│   ├── settings.ts         # 设置弹窗开关与当前 tab
│   ├── connections.ts      # 连接配置与试连状态
│   └── theme.ts            # 深/亮色主题
└── App.vue         # 启动引导、鉴权失败态、全局错误提示、快捷键
```

## 契约要点

- 令牌只存内存，来自入口 URL 的 `?token=`，不写 localStorage。
- SSE 是唯一实时通道，不轮询；断线重连后重拉 `/api/state` 校准（服务端不补历史事件）。
- 同一时刻只允许一个 turn，重复发送后端返回 409。
- 审批决策值：`once` / `session` / `always` / `deny`；服务端 600 秒无决策自动 deny。
- 工具卡的只读/写标签是前端静态分类；Ops 工具的只读由后端按参数动态判定，以审批卡为准。
- 切换会话会经 `/api/sessions/{id}` 拉取历史 block，由 `lib/history.ts` 配对 tool_use/tool_result 回放为工具卡。
- 连接试连失败不抛 HTTP 错误，返回 `{ok:false,error}` 供表单内联展示；编辑连接时空密码表示保持原密码。
- 模型文本走 markdown 渲染（`MarkdownText.vue`），先 HTML 转义再解析，`*`/列表/代码块按格式呈现且杜绝脚本注入。
- 颜色令牌是 RGB 通道（`--c-*`）+ Tailwind `rgb(var() / <alpha-value>)`，否则 `bg-accent/10` 这类透明度类不会生成；新增颜色必须沿用通道写法。
- 工作区切换与新会话的文件夹选择走 `/api/workspace/pick` 原生对话框，不接受手输路径；切换工作区会重建工具注册表并清空审批记忆。
- 切换到历史会话后直接发消息即续写（消息追加到该会话 JSONL）；`/api/sessions/clear` 清空当前工作区全部历史并自动开空白会话。
