import { reactive } from 'vue'
import { api, ApiError, getToken } from '../lib/api'
import { hydrateHistory } from '../lib/history'
import { connectEvents } from '../lib/sse'
import type { ChatItem, ModelInfo, SessionMeta, StateInfo, StreamEvent } from '../lib/types'

interface AppState {
  ready: boolean
  authError: string
  sseConnected: boolean
  running: boolean
  state: StateInfo | null
  model: ModelInfo | null
  sessions: SessionMeta[]
  currentSessionId: string
  items: ChatItem[]
  inputTokens: number
  outputTokens: number
  pendingApprovalId: string | null
  globalError: string
}

export const app = reactive<AppState>({
  ready: false,
  authError: '',
  sseConnected: false,
  running: false,
  state: null,
  model: null,
  sessions: [],
  currentSessionId: '',
  items: [],
  inputTokens: 0,
  outputTokens: 0,
  pendingApprovalId: null,
  globalError: '',
})

let seq = 0
const nextKey = () => `k${++seq}`

function pushText(kind: 'text' | 'thinking' | 'notice' | 'error', text: string) {
  const last = app.items[app.items.length - 1]
  // 同类文本连续到达时合并，避免一个流式 token 生成一个 DOM 节点。
  if (last && last.kind === kind) {
    last.text = (last.text ?? '') + text
  } else {
    app.items.push({ key: nextKey(), kind, text })
  }
}

function handleEvent(e: StreamEvent) {
  switch (e.type) {
    case 'turn_start':
      app.running = true
      app.globalError = ''
      break
    case 'text':
      pushText('text', e.text ?? '')
      break
    case 'thinking':
      pushText('thinking', e.text ?? '')
      break
    case 'notice':
      pushText('notice', e.text ?? '')
      break
    case 'error':
      pushText('error', e.error ?? '未知错误')
      break
    case 'tool_start':
      app.items.push({
        key: nextKey(),
        kind: 'tool',
        toolId: e.id,
        name: e.name,
        args: e.args ?? {},
        done: false,
        startedAt: e.ts,
      })
      break
    case 'tool_result': {
      const tool = [...app.items].reverse().find((i) => i.kind === 'tool' && i.toolId === e.id)
      if (tool) {
        tool.output = e.output ?? ''
        tool.isError = !!e.is_error
        tool.done = true
      }
      break
    }
    case 'approval':
      app.items.push({
        key: nextKey(),
        kind: 'approval',
        approvalId: e.id,
        name: e.name,
        args: e.args ?? {},
        text: e.reason ?? '',
        decided: false,
      })
      app.pendingApprovalId = e.id ?? null
      break
    case 'approval_decided': {
      const approval = app.items.find((i) => i.kind === 'approval' && i.approvalId === e.id)
      if (approval) approval.decided = true
      if (app.pendingApprovalId === e.id) app.pendingApprovalId = null
      break
    }
    case 'usage':
      app.inputTokens += Number(e.usage?.input_tokens ?? 0)
      app.outputTokens += Number(e.usage?.output_tokens ?? 0)
      break
    case 'turn_end':
      refreshSessions()
      break
    case 'idle':
      app.running = false
      app.pendingApprovalId = null
      refreshSessions()
      break
  }
}

async function refreshSessions() {
  try {
    const { sessions } = await api.sessions()
    app.sessions = sessions
    app.currentSessionId = app.state?.session_id ?? app.currentSessionId
  } catch {
    /* 列表刷新失败不影响主流程 */
  }
}

let disconnect: (() => void) | null = null

async function loadHistory(sessionId: string): Promise<ChatItem[]> {
  try {
    const detail = await api.sessionDetail(sessionId)
    return hydrateHistory(detail.messages ?? [])
  } catch {
    return []
  }
}

export async function bootstrap(): Promise<void> {
  if (!getToken()) {
    app.authError = '入口缺少 token，请从桌面应用重新打开。'
    app.ready = true
    return
  }
  try {
    const [state, model, { sessions }] = await Promise.all([api.state(), api.model(), api.sessions()])
    app.state = state
    app.model = model
    app.sessions = sessions
    app.currentSessionId = state.session_id
    app.running = state.running
    app.ready = true
    app.items = await loadHistory(state.session_id)
    disconnect = connectEvents(
      handleEvent,
      (connected) => (app.sseConnected = connected),
      () => {
        // 重连后服务端不补事件，用快照重新校准运行态。
        api.state().then((s) => {
          app.state = s
          app.running = s.running
          app.currentSessionId = s.session_id
        })
      },
    )
  } catch (err) {
    app.ready = true
    app.authError = err instanceof ApiError ? err.message : '服务连接失败'
  }
}

export function shutdown(): void {
  disconnect?.()
  disconnect = null
}

export async function sendMessage(text: string): Promise<void> {
  if (!text.trim() || app.running) return
  app.items.push({ key: nextKey(), kind: 'user', text })
  try {
    await api.send(text)
  } catch (err) {
    app.globalError = err instanceof ApiError ? err.message : '发送失败'
  }
}

export async function stopTurn(): Promise<void> {
  try {
    await api.stop()
  } catch {
    /* 中断失败由下一次状态校准反映 */
  }
}

export async function decide(approvalId: string, decision: string): Promise<void> {
  try {
    await api.decide(approvalId, decision)
    const item = app.items.find((i) => i.kind === 'approval' && i.approvalId === approvalId)
    if (item) item.decision = decision
  } catch (err) {
    app.globalError = err instanceof ApiError ? err.message : '审批提交失败'
  }
}

export async function newSession(): Promise<void> {
  const { id } = await api.newSession()
  app.items = []
  app.currentSessionId = id
  await refreshSessions()
  if (app.state) app.state.session_id = id
}

export async function clearAllSessions(): Promise<void> {
  const res = await api.clearSessions()
  app.items = []
  app.currentSessionId = res.current_id
  if (app.state) app.state.session_id = res.current_id
  await refreshSessions()
}

// 调起系统原生文件夹选择器（非输入路径），切换工作区后会话与注册表全部重建。
export async function pickAndSwitchWorkspace(): Promise<void> {
  const { path } = await api.workspacePick()
  if (!path) return
  await api.switchWorkspace(path)
  const [state, { sessions }] = await Promise.all([api.state(), api.sessions()])
  app.state = state
  app.sessions = sessions
  app.currentSessionId = state.session_id
  app.items = await loadHistory(state.session_id)
}

export async function selectSession(id: string): Promise<void> {
  if (id === app.currentSessionId || app.running) return
  await api.loadSession(id)
  app.currentSessionId = id
  if (app.state) app.state.session_id = id
  app.items = await loadHistory(id)
  await refreshSessions()
}

export async function removeSession(id: string): Promise<void> {
  const res = await api.deleteSession(id)
  if (id === app.currentSessionId) {
    app.currentSessionId = res.current_id
    if (app.state) app.state.session_id = res.current_id
    app.items = await loadHistory(res.current_id)
  }
  await refreshSessions()
}

export async function forkSession(id: string): Promise<void> {
  if (!id || app.running) return
  try {
    const forked = await api.fork(id)
    app.currentSessionId = forked.id
    if (app.state) app.state.session_id = forked.id
    app.items = await loadHistory(forked.id)
    await refreshSessions()
  } catch (err) {
    app.globalError = err instanceof ApiError ? err.message : '分支会话失败'
  }
}

export function forkCurrent(): Promise<void> {
  return forkSession(app.currentSessionId)
}
