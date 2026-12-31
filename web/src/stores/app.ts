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
  /** 本页 SSE 累计用量（切会话会清零，随后可被服务端会话用量覆盖） */
  inputTokens: number
  outputTokens: number
  /** 当前上下文估算（字符/4） */
  contextTokens: number | null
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
  contextTokens: null,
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
        readOnly: e.read_only,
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
      void refreshTokenStats()
      break
    case 'idle':
      app.running = false
      app.pendingApprovalId = null
      refreshSessions()
      void refreshTokenStats()
      break
  }
}

export async function refreshTokenStats(): Promise<void> {
  try {
    const stats = await api.sessionTokens()
    app.contextTokens = Number(stats.tokens) || 0
    if (typeof stats.input_tokens === 'number') app.inputTokens = stats.input_tokens
    if (typeof stats.output_tokens === 'number') app.outputTokens = stats.output_tokens
  } catch {
    /* 估算失败不阻塞界面；保留已有数字 */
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
    app.currentSessionId = state.has_session === false ? '' : state.session_id
    app.running = state.running
    app.ready = true
    app.items = state.has_session === false ? [] : await loadHistory(state.session_id)
    await refreshTokenStats()
    disconnect = connectEvents(
      handleEvent,
      (connected) => (app.sseConnected = connected),
      () => {
        void resyncAfterReconnect()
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

/** SSE 重连后服务端不补历史帧：用会话快照重建条目，避免工具卡卡在「运行中」。 */
async function resyncAfterReconnect(): Promise<void> {
  try {
    const s = await api.state()
    app.state = s
    app.running = s.running
    app.currentSessionId = s.session_id
    const items = await loadHistory(s.session_id)
    if (s.running) {
      for (const it of items) {
        if (it.kind === 'tool' && it.output === undefined) it.done = false
      }
    } else {
      app.pendingApprovalId = null
    }
    app.items = items
  } catch {
    /* 校准失败时保留现有 UI，等待下一次事件或手动刷新 */
  }
}

export async function sendMessage(text: string): Promise<void> {
  if (!text.trim() || app.running) return
  app.items.push({ key: nextKey(), kind: 'user', text })
  try {
    await api.send(text)
    // 空项目首条消息会落盘新会话，刷新侧栏
    if (app.state && app.state.has_session === false) {
      app.state.has_session = true
      await refreshSessions()
      const state = await api.state()
      app.state = state
      app.currentSessionId = state.session_id
    }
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
  if (app.state) {
    app.state.session_id = id
    app.state.has_session = true
  }
}

export async function clearAllSessions(): Promise<void> {
  await api.clearSessions()
  app.items = []
  app.currentSessionId = ''
  if (app.state) {
    app.state.has_session = false
    app.state.session_id = ''
  }
  await refreshSessions()
}

async function applyWorkspaceSwitch(): Promise<void> {
  const [state, { sessions }] = await Promise.all([api.state(), api.sessions()])
  app.state = state
  app.sessions = sessions
  app.currentSessionId = state.has_session === false ? '' : state.session_id
  app.items = state.has_session === false ? [] : await loadHistory(state.session_id)
}

// 调起系统原生文件夹选择器（非输入路径），切换工作区后会话与注册表全部重建。
export async function pickAndSwitchWorkspace(): Promise<void> {
  const { path } = await api.workspacePick()
  if (!path) return
  await api.switchWorkspace(path)
  await applyWorkspaceSwitch()
}

/** 切换到已记录的项目路径（侧栏一点切换）。 */
export async function switchToWorkspace(path: string): Promise<void> {
  if (!path || app.running) return
  if (path === app.state?.workspace && app.state.workspace_selected !== false) return
  await api.switchWorkspace(path)
  await applyWorkspaceSwitch()
}

/** 关闭当前项目，回到选择页；不删除磁盘上的文件夹。 */
export async function closeCurrentWorkspace(): Promise<void> {
  if (app.running) return
  await api.closeWorkspace()
  const state = await api.state()
  app.state = state
  app.sessions = []
  app.currentSessionId = ''
  app.items = []
}

export async function selectSession(id: string): Promise<void> {
  if (id === app.currentSessionId || app.running) return
  await api.loadSession(id)
  app.currentSessionId = id
  if (app.state) app.state.session_id = id
  app.items = await loadHistory(id)
  app.inputTokens = 0
  app.outputTokens = 0
  app.contextTokens = null
  await refreshSessions()
  await refreshTokenStats()
}

/** 压缩后或需要强制刷新当前会话视图时调用。 */
export async function reloadCurrentSession(): Promise<void> {
  const id = app.currentSessionId || app.state?.session_id
  if (!id) return
  app.items = await loadHistory(id)
}

export async function removeSession(id: string): Promise<void> {
  const res = await api.deleteSession(id)
  if (id === app.currentSessionId) {
    const state = await api.state()
    app.state = state
    app.currentSessionId = state.has_session === false ? '' : (res.current_id || state.session_id)
    app.items = state.has_session === false ? [] : await loadHistory(app.currentSessionId)
  }
  await refreshSessions()
}

export async function forkCurrent(): Promise<void> {
  if (!app.currentSessionId || app.running) return
  const forked = await api.fork(app.currentSessionId)
  app.currentSessionId = forked.id
  if (app.state) app.state.session_id = forked.id
  app.items = await loadHistory(forked.id)
  await refreshSessions()
}
