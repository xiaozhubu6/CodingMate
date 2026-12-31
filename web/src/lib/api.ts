import type {
  ConnectionDraft,
  ConnectionProfile,
  McpServer,
  ModelInfo,
  ModelProfile,
  ProbeResult,
  SessionDetail,
  SessionMeta,
  SkillInfo,
  StateInfo,
} from './types'
import type { CompactResult, TokenStats, UsageStats } from './types'

// 令牌只保存在内存，来自入口 URL 的 ?token=；不落 localStorage。
let token = new URLSearchParams(location.search).get('token') ?? ''

export function getToken(): string {
  return token
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      'X-API-Token': token,
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  })
  if (res.status === 401) {
    // 令牌失效不可恢复：停止后续请求，交由界面提示重启。
    token = ''
    throw new ApiError(401, '令牌失效，请重启应用')
  }
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = (await res.json())?.detail ?? detail
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new ApiError(res.status, detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  state: () => request<StateInfo>('/api/state'),
  model: () => request<ModelInfo>('/api/model'),
  sessions: () => request<{ sessions: SessionMeta[] }>('/api/sessions'),
  sessionsFor: (workspace: string) =>
    request<{ sessions: SessionMeta[] }>(
      `/api/sessions?workspace=${encodeURIComponent(workspace)}`,
    ),
  sessionDetail: (id: string) => request<SessionDetail>(`/api/sessions/${id}`),
  clearSessions: () =>
    request<{ ok: boolean; removed: number; current_id: string }>('/api/sessions/clear', { method: 'POST' }),
  workspacePick: () => request<{ path: string | null }>('/api/workspace/pick', { method: 'POST' }),
  filesTree: () => request<{ tree: unknown[] }>('/api/files/tree'),
  filesContent: (path: string) =>
    request<{ path: string; content: string }>(`/api/files/content?path=${encodeURIComponent(path)}`),
  filesSave: (path: string, content: string) =>
    request<{ ok: boolean; path: string }>(`/api/files/content?path=${encodeURIComponent(path)}`, {
      method: 'PUT',
      body: JSON.stringify({ content }),
    }),
  filesDelete: (path: string) =>
    request<{ ok: boolean }>('/api/files/delete', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  gitDiff: () => request<{ diff?: string; [key: string]: unknown }>('/api/git/diff'),
  switchWorkspace: (path: string) =>
    request<{ ok: boolean; workspace: string }>('/api/workspace', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  closeWorkspace: () =>
    request<{ ok: boolean; workspace_selected: boolean }>('/api/workspace/close', {
      method: 'POST',
    }),
  newSession: () => request<{ id: string }>('/api/sessions', { method: 'POST' }),
  loadSession: (id: string) => request<{ ok: boolean }>(`/api/sessions/${id}/load`, { method: 'POST' }),
  deleteSession: (id: string) =>
    request<{ ok: boolean; current_id: string }>(`/api/sessions/${id}/delete`, { method: 'POST' }),
  fork: (id: string) => request<{ id: string; title: string }>(`/api/sessions/${id}/fork`, { method: 'POST' }),
  send: (text: string, attachments: string[] = []) =>
    request<{ ok: boolean }>('/api/send', { method: 'POST', body: JSON.stringify({ text, attachments }) }),
  stop: () => request<{ ok: boolean }>('/api/stop', { method: 'POST' }),
  decide: (approvalId: string, decision: string) =>
    request<{ ok: boolean }>(`/api/approvals/${approvalId}/decide`, {
      method: 'POST',
      body: JSON.stringify({ decision }),
    }),
  runtime: () =>
    request<{ tasks: unknown[]; workers: unknown[]; cron: unknown[]; teams: unknown[] }>('/api/runtime'),
  setModel: (patch: { model?: string; effort?: string }) =>
    request<{ ok: boolean; resolved_model: string }>('/api/model', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),
  setModelKey: (patch: { api_key?: string; base_url?: string; model?: string; effort?: string }) =>
    request<{ ok: boolean; key_configured: boolean; resolved_model: string }>('/api/model/key', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),
  testModel: (patch: { model?: string; api_key?: string; base_url?: string }) =>
    request<{ ok: boolean; latency_ms?: number; reply?: string; error?: string }>('/api/model/test', {
      method: 'POST',
      body: JSON.stringify(patch),
    }),
  setPermissionMode: (mode: string) =>
    request<{ ok: boolean }>('/api/permission-mode', { method: 'POST', body: JSON.stringify({ decision: mode }) }),
  getSandbox: () => request<{ enabled: boolean; available: boolean }>('/api/sandbox'),
  setSandbox: (enabled: boolean) =>
    request<{ ok: boolean; enabled: boolean; available: boolean }>('/api/sandbox', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),
  connections: () =>
    request<{ connections: ConnectionProfile[]; kinds: string[]; default_ports: Record<string, number> }>(
      '/api/connections',
    ),
  createConnection: (draft: ConnectionDraft) =>
    request<{ ok: boolean; connection: ConnectionProfile }>('/api/connections', {
      method: 'POST',
      body: JSON.stringify(draft),
    }),
  updateConnection: (id: string, patch: Partial<ConnectionDraft>) =>
    request<{ ok: boolean; connection: ConnectionProfile }>(`/api/connections/${id}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),
  deleteConnection: (id: string) =>
    request<{ ok: boolean }>(`/api/connections/${id}`, { method: 'DELETE' }),
  probeConnection: (draft: ConnectionDraft) =>
    request<ProbeResult>('/api/connections/test', { method: 'POST', body: JSON.stringify(draft) }),
  testSavedConnection: (id: string) =>
    request<ProbeResult>(`/api/connections/${id}/test`, { method: 'POST' }),

  // 模型档案
  modelProfiles: () => request<{ profiles: ModelProfile[]; active_id: string }>('/api/model-profiles'),
  createModelProfile: (data: Partial<ModelProfile> & { name: string; model: string }) =>
    request<{ ok: boolean; profile: ModelProfile }>('/api/model-profiles', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  updateModelProfile: (id: string, patch: Record<string, unknown>) =>
    request<{ ok: boolean; profile: ModelProfile }>(`/api/model-profiles/${id}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),
  deleteModelProfile: (id: string) =>
    request<{ ok: boolean }>(`/api/model-profiles/${id}`, { method: 'DELETE' }),
  activateModelProfile: (id: string) =>
    request<{ ok: boolean; resolved_model: string }>(`/api/model-profiles/${id}/activate`, { method: 'POST' }),

  // MCP
  mcpList: (probe = false) =>
    request<{ servers: McpServer[]; problems: string[] }>(`/api/mcp${probe ? '?probe=1' : ''}`),
  mcpAdd: (name: string, config: Record<string, unknown>) =>
    request<{ ok: boolean }>('/api/mcp', { method: 'POST', body: JSON.stringify({ name, config }) }),
  mcpDelete: (name: string) => request<{ ok: boolean }>(`/api/mcp/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  mcpRestart: (name: string) =>
    request<{ status?: string; detail?: string }>(
      `/api/mcp/${encodeURIComponent(name)}/restart`,
      { method: 'POST' },
    ),

  // Skills
  skillsList: () => request<{ skills: SkillInfo[] }>('/api/skills'),
  skillDetail: (name: string) => request<SkillInfo>(`/api/skills/${encodeURIComponent(name)}`),
  skillPickFolder: () => request<{ path: string | null }>('/api/skills/pick', { method: 'POST' }),
  skillInstall: (source: string) =>
    request<{ ok: boolean }>('/api/skills/install', { method: 'POST', body: JSON.stringify({ source }) }),
  skillUninstall: (name: string) =>
    request<{ ok: boolean }>(`/api/skills/${encodeURIComponent(name)}`, { method: 'DELETE' }),

  // 压缩 / token 统计
  sessionTokens: () => request<TokenStats>('/api/session/tokens'),
  usageStats: () => request<UsageStats>('/api/usage'),
  compactSession: () => request<CompactResult>('/api/session/compact', { method: 'POST' }),
}
