// 与后端 SSE/REST 契约对应的类型。事件名与 server/bridge.py 的广播一一对应。

export interface StateInfo {
  workspace: string
  model: string
  permission_mode: string
  sandbox: boolean
  sandbox_available: boolean
  running: boolean
  session_id: string
}

export interface ModelInfo {
  model: string
  resolved_model: string
  effort: string
  key_configured: boolean
  base_url: string
}

export interface SessionMeta {
  id: string
  title: string
  created_at?: number
  updated_at?: number
  [key: string]: unknown
}

export type EventType =
  | 'turn_start'
  | 'text'
  | 'thinking'
  | 'tool_start'
  | 'tool_result'
  | 'usage'
  | 'notice'
  | 'approval'
  | 'approval_decided'
  | 'turn_end'
  | 'idle'
  | 'error'

export interface StreamEvent {
  type: EventType
  ts: number
  id?: string
  name?: string
  args?: Record<string, unknown>
  output?: string
  is_error?: boolean
  text?: string
  reason?: string
  error?: string
  usage?: { input_tokens?: number; output_tokens?: number; [key: string]: unknown }
  summary?: unknown
}

export type ItemKind = 'user' | 'text' | 'thinking' | 'tool' | 'approval' | 'notice' | 'error'

export interface ChatItem {
  key: string
  kind: ItemKind
  text?: string
  // 工具卡
  toolId?: string
  name?: string
  args?: Record<string, unknown>
  output?: string
  isError?: boolean
  done?: boolean
  startedAt?: number
  // 审批卡
  approvalId?: string
  decided?: boolean
  decision?: string
}

export type Decision = 'once' | 'session' | 'always' | 'deny'
