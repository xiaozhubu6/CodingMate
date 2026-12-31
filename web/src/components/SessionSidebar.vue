<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  app,
  clearAllSessions,
  newSession,
  removeSession,
  selectSession,
  switchToWorkspace,
} from '../stores/app'
import {
  ensureProject,
  listOpenProjects,
  projects,
  refreshProjectSessions,
  setProjectExpanded,
  toggleProjectExpanded,
} from '../stores/projects'
import type { SessionMeta } from '../lib/types'

const keyword = ref('')

const currentPath = computed(() => app.state?.workspace ?? '')
const currentName = computed(() => currentPath.value.split('/').filter(Boolean).pop() ?? '—')

const projectList = computed(() => {
  const list = [...listOpenProjects()]
  if (currentPath.value && !list.some((p) => p.path === currentPath.value)) {
    list.push({
      path: currentPath.value,
      name: currentName.value,
      expanded: true,
      open: true,
    })
  }
  return list
})

function sessionsOf(path: string): SessionMeta[] {
  const all = projects.sessionsByPath[path] ?? (path === currentPath.value ? app.sessions : [])
  const q = keyword.value.trim().toLowerCase()
  if (!q) return all
  return all.filter((s) => (s.title ?? '').toLowerCase().includes(q) || s.id.includes(q))
}

function relativeTime(ts?: number): string {
  if (!ts) return ''
  const sec = Math.max(0, Math.floor(Date.now() / 1000 - (ts > 1e12 ? ts / 1000 : ts)))
  if (sec < 60) return `${sec}s`
  if (sec < 3600) return `${Math.floor(sec / 60)}m`
  if (sec < 86400) return `${Math.floor(sec / 3600)}h`
  return `${Math.floor(sec / 86400)}d`
}

onMounted(() => {
  if (currentPath.value) ensureProject(currentPath.value, { expand: true })
  for (const p of listOpenProjects()) {
    if (p.expanded) void refreshProjectSessions(p.path)
  }
})

function onProjectClick(path: string) {
  toggleProjectExpanded(path)
}

async function ensureWorkspace(path: string) {
  if (path === currentPath.value) return
  await switchToWorkspace(path)
}

async function createSessionUnder(path: string) {
  setProjectExpanded(path, true)
  await ensureWorkspace(path)
  await newSession()
  await refreshProjectSessions(path)
}

async function openSession(path: string, id: string) {
  await ensureWorkspace(path)
  if (id !== app.currentSessionId) await selectSession(id)
  setProjectExpanded(path, true)
}

async function removeOne(path: string, id: string, title: string) {
  if (!window.confirm(`删除会话「${title || '未命名会话'}」？此操作不可恢复。`)) return
  await ensureWorkspace(path)
  await removeSession(id)
  await refreshProjectSessions(path)
}

async function clearUnder(path: string) {
  const n = sessionsOf(path).length
  const name = path.split('/').filter(Boolean).pop() || path
  if (!window.confirm(`确定删除「${name}」下全部 ${n} 个会话？此操作不可恢复。`)) return
  await ensureWorkspace(path)
  await clearAllSessions()
  await refreshProjectSessions(path)
}

</script>

<template>
  <aside class="w-full h-full flex flex-col bg-surface border-r border-line min-h-0">
    <div class="px-3 pt-2.5 pb-2 border-b border-line">
      <div class="flex items-center gap-2 mb-2 px-0.5">
        <span class="text-[11px] font-semibold tracking-wide text-muted uppercase">会话</span>
        <span class="flex-1" />
        <button
          class="h-[26px] px-2.5 rounded-md bg-accent/10 text-accent text-[11.5px] font-medium hover:bg-accent/20 disabled:opacity-40"
          :disabled="app.running || !currentPath"
          @click="createSessionUnder(currentPath)"
        >+ 新会话</button>
      </div>
      <div class="h-[30px] rounded-lg bg-surface-2 border border-line flex items-center gap-2 px-2.5 text-faint text-xs">
        ⌕
        <input
          v-model="keyword"
          class="bg-transparent outline-none flex-1 text-ink placeholder:text-faint"
          placeholder="搜索会话…"
        />
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-2 py-2">
      <div v-for="p in projectList" :key="p.path" class="mb-0.5">
        <button
          class="w-full h-8 flex items-center gap-1.5 px-2 rounded-lg text-[13px] font-medium text-left disabled:opacity-50"
          :class="p.path === currentPath ? 'bg-accent/10 text-ink-strong' : 'text-ink hover:bg-surface-2'"
          :title="p.path"
          :disabled="app.running && p.path !== currentPath"
          @click="onProjectClick(p.path)"
        >
          <span class="w-3.5 text-[9px] text-faint shrink-0">{{ p.expanded ? '▾' : '▸' }}</span>
          <span class="flex-1 truncate">{{ p.name }}</span>
          <span class="font-mono text-[10px] text-faint">{{ sessionsOf(p.path).length }}</span>
        </button>

        <div v-if="p.expanded" class="ml-3.5 border-l border-line pl-0 py-1">
          <div v-if="sessionsOf(p.path).length" class="flex items-center gap-2 px-2 mb-1">
            <button
              class="text-[11px] text-faint hover:text-danger"
              @click="clearUnder(p.path)"
            >清空</button>
          </div>
          <button
            v-for="s in sessionsOf(p.path)"
            :key="s.id"
            class="group w-full h-[30px] flex items-center gap-2 pl-3.5 pr-1.5 rounded-r-lg text-left text-[12.5px] border-l"
            :class="p.path === currentPath && s.id === app.currentSessionId
              ? 'bg-accent/[0.06] text-ink-strong border-accent'
              : 'text-muted border-transparent hover:bg-surface-2 hover:text-ink'"
            :disabled="app.running && !(p.path === currentPath && s.id === app.currentSessionId)"
            @click="openSession(p.path, s.id)"
          >
            <span
              class="w-[5px] h-[5px] rounded-full shrink-0"
              :class="p.path === currentPath && s.id === app.currentSessionId ? 'bg-accent' : 'bg-faint'"
            />
            <span class="flex-1 truncate">{{ s.title || '未命名会话' }}</span>
            <span class="font-mono text-[10px] text-faint group-hover:hidden">{{ relativeTime(s.updated_at as number | undefined) }}</span>
            <button
              class="hidden group-hover:grid place-items-center w-[22px] h-[22px] rounded-md text-faint hover:text-danger hover:bg-danger/10 text-xs"
              title="删除会话"
              :disabled="app.running"
              @click.stop="removeOne(p.path, s.id, s.title)"
            >✕</button>
          </button>
          <p v-if="sessionsOf(p.path).length === 0" class="px-3 py-2 text-xs text-faint">暂无会话</p>
        </div>
      </div>
      <p v-if="projectList.length === 0" class="text-center text-faint text-xs py-8">还没有会话</p>
    </div>
  </aside>
</template>
