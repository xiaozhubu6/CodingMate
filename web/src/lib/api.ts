import type { ModelInfo, SessionMeta, StateInfo } from './types'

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
}
