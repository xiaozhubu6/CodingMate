// 与后端 SSE/REST 契约对应的类型。事件名与 server/bridge.py 的广播一一对应。

export interface StateInfo {
  workspace: string
  workspace_selected?: boolean
  branch?: string
  model: string
  permission_mode: string
  sandbox: boolean
  sandbox_available: boolean
  running: boolean
  session_id: string
  key_configured?: boolean
  /** false：当前项目尚无落盘会话（仅占位） */
  has_session?: boolean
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
  read_only?: boolean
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
  // 引擎按工具 + 参数判定的只读标记（Browser 等混合读写工具按 action 变化）
  readOnly?: boolean
  // 审批卡
  approvalId?: string
  decided?: boolean
  decision?: string
}

export type Decision = 'once' | 'session' | 'always' | 'deny'

// 会话历史中的 block，形状对应后端 models.Block 的序列化结果。
export interface HistoryBlock {
  type: 'text' | 'thinking' | 'tool_use' | 'tool_result' | 'image' | 'document'
  text?: string
  thinking?: string
  id?: string
  name?: string
  input?: Record<string, unknown>
  content?: string
  is_error?: boolean
  media_type?: string
}

export interface HistoryMessage {
  role: 'user' | 'assistant'
  blocks: HistoryBlock[]
}

export interface SessionDetail {
  id: string
  title: string
  messages: HistoryMessage[]
}

// 连接 profile 的脱敏视图（后端 ConnectionProfile.redacted）。
export interface ConnectionProfile {
  id: string
  kind: 'ssh' | 'mysql' | 'postgres' | 'redis' | 'es'
  name: string
  host: string
  port: number
  username: string
  database: string
  extra: Record<string, unknown>
  has_password: boolean
}

export interface ConnectionDraft {
  kind: string
  name: string
  host: string
  port: number
  username: string
  password: string
  database: string
  extra: Record<string, unknown>
}

export interface ProbeResult {
  ok: boolean
  detail?: string
  error?: string
}

export interface ModelProfile {
  id: string
  name: string
  model: string
  base_url: string
  effort: string
  has_key: boolean
}

export interface McpServer {
  name: string
  transport: 'http' | 'stdio' | string
  url: string
  command: string
  args: string[]
  status: string
}

export interface SkillInfo {
  name: string
  description: string
  path: string
  body?: string
}

export interface CompactResult {
  ok: boolean
  before_tokens: number
  after_tokens: number
  trimmed_tool_results: number
  summarized: boolean
  unchanged?: boolean
}

export interface UsageTotals {
  input_tokens: number
  output_tokens: number
  total_tokens: number
}

export interface UsageStats {
  total: UsageTotals
}

export interface TokenStats {
  tokens: number
  input_tokens?: number
  output_tokens?: number
}
