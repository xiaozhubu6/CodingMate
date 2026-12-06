import { reactive } from 'vue'
import { api, ApiError } from '../lib/api'
import type { ConnectionDraft, ConnectionProfile, ProbeResult } from '../lib/types'

interface ConnState {
  profiles: ConnectionProfile[]
  kinds: string[]
  defaultPorts: Record<string, number>
  loading: boolean
  formError: string
  probe: ProbeResult | null
  probing: boolean
}

export const connState = reactive<ConnState>({
  profiles: [],
  kinds: ['ssh', 'mysql', 'postgres', 'redis', 'es'],
  defaultPorts: {},
  loading: false,
  formError: '',
  probe: null,
  probing: false,
})

export async function loadConnections(): Promise<void> {
  connState.loading = true
  try {
    const data = await api.connections()
    connState.profiles = data.connections
    connState.kinds = data.kinds
    connState.defaultPorts = data.default_ports
  } catch (err) {
    connState.formError = err instanceof ApiError ? err.message : '连接列表加载失败'
  } finally {
    connState.loading = false
  }
}

export function emptyDraft(kind = 'redis'): ConnectionDraft {
  return {
    kind,
    name: '',
    host: 'localhost',
    port: connState.defaultPorts[kind] ?? 0,
    username: '',
    password: '',
    database: '',
    extra: {},
  }
}

export async function probeDraft(draft: ConnectionDraft): Promise<void> {
  connState.probing = true
  connState.probe = null
  try {
    connState.probe = await api.probeConnection(draft)
  } catch (err) {
    connState.probe = { ok: false, error: err instanceof ApiError ? err.message : '试连失败' }
  } finally {
    connState.probing = false
  }
}

export async function probeSaved(id: string): Promise<void> {
  connState.probing = true
  connState.probe = null
  try {
    connState.probe = await api.testSavedConnection(id)
  } catch (err) {
    connState.probe = { ok: false, error: err instanceof ApiError ? err.message : '试连失败' }
  } finally {
    connState.probing = false
  }
}

export async function createConnection(draft: ConnectionDraft): Promise<boolean> {
  try {
    await api.createConnection(draft)
    connState.formError = ''
    await loadConnections()
    return true
  } catch (err) {
    connState.formError = err instanceof ApiError ? err.message : '创建失败'
    return false
  }
}

export async function updateConnection(id: string, patch: Partial<ConnectionDraft>): Promise<boolean> {
  try {
    await api.updateConnection(id, patch)
    connState.formError = ''
    await loadConnections()
    return true
  } catch (err) {
    connState.formError = err instanceof ApiError ? err.message : '更新失败'
    return false
  }
}

export async function removeConnection(id: string): Promise<void> {
  await api.deleteConnection(id)
  await loadConnections()
}
