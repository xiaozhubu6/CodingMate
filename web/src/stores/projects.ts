import { reactive, watch } from 'vue'
import { api } from '../lib/api'
import type { SessionMeta } from '../lib/types'
import { app } from './app'

const STORAGE_KEY = 'codingmate-projects-v2'
const MAX = 24

export interface ProjectFolder {
  path: string
  name: string
  expanded: boolean
  open: boolean
}

function nameOf(path: string): string {
  return path.split('/').filter(Boolean).pop() || path
}

function load(): ProjectFolder[] {
  try {
    let rawText = localStorage.getItem(STORAGE_KEY)
    // 从旧「最近项目」键迁移，保留当时顺序，不再置顶当前项
    if (!rawText) {
      rawText = localStorage.getItem('codingmate-recent-projects')
      if (rawText) localStorage.setItem(STORAGE_KEY, rawText)
    }
    const raw = JSON.parse(rawText || '[]')
    if (!Array.isArray(raw)) return []
    return raw
      .filter((p) => p && typeof p.path === 'string')
      .map((p) => ({
        path: String(p.path),
        name: String(p.name || nameOf(p.path)),
        expanded: !!p.expanded,
        open: p.open !== false,
      }))
  } catch {
    return []
  }
}

function persist() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(projects.list))
}

export const projects = reactive<{
  list: ProjectFolder[]
  sessionsByPath: Record<string, SessionMeta[]>
}>({
  list: load(),
  sessionsByPath: {},
})

/** 加入项目列表；已存在则不改顺序。 */
export function ensureProject(path: string, opts?: { expand?: boolean }): void {
  if (!path) return
  const existing = projects.list.find((p) => p.path === path)
  if (existing) {
    existing.name = nameOf(path)
    existing.open = true
    if (opts?.expand) existing.expanded = true
    persist()
    return
  }
  projects.list.push({
    path,
    name: nameOf(path),
    expanded: opts?.expand ?? false,
    open: true,
  })
  while (projects.list.length > MAX) projects.list.shift()
  persist()
}

/** @deprecated 兼容旧调用名 */
export function rememberProject(path: string): void {
  ensureProject(path)
}

export function toggleProjectExpanded(path: string): void {
  const p = projects.list.find((x) => x.path === path)
  if (!p) return
  p.expanded = !p.expanded
  persist()
  if (p.expanded) void refreshProjectSessions(path)
}

export function setProjectExpanded(path: string, expanded: boolean): void {
  const p = projects.list.find((x) => x.path === path)
  if (!p) return
  p.expanded = expanded
  persist()
  if (expanded) void refreshProjectSessions(path)
}

export function listOpenProjects(): ProjectFolder[] {
  return projects.list.filter((p) => p.open)
}

export function closeProject(path: string): void {
  const item = projects.list.find((p) => p.path === path)
  if (!item) return
  item.open = false
  persist()
}

export function removeProject(path: string): void {
  closeProject(path)
}

/** @deprecated */
export function removeRecentProject(path: string): void {
  removeProject(path)
}

export async function refreshProjectSessions(path: string): Promise<SessionMeta[]> {
  try {
    const { sessions } = await api.sessionsFor(path)
    projects.sessionsByPath[path] = sessions
    return sessions
  } catch {
    projects.sessionsByPath[path] = projects.sessionsByPath[path] ?? []
    return projects.sessionsByPath[path]
  }
}

export async function refreshAllExpandedSessions(): Promise<void> {
  await Promise.all(
    projects.list.filter((p) => p.open && p.expanded).map((p) => refreshProjectSessions(p.path)),
  )
}

// 当前工作区变化：确保在列表中（不置顶），并刷新其会话缓存
watch(
  () => [app.state?.workspace_selected, app.state?.workspace] as const,
  ([selected, ws]) => {
    if (!selected || !ws) return
    ensureProject(ws)
    void refreshProjectSessions(ws)
  },
)

watch(
  () => app.sessions,
  (sessions) => {
    const ws = app.state?.workspace
    if (!ws) return
    projects.sessionsByPath[ws] = sessions
  },
  { deep: true },
)
