<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  app,
  clearAllSessions,
  newSession,
  pickAndSwitchWorkspace,
  removeSession,
  selectSession,
  switchToWorkspace,
} from '../stores/app'
import {
  ensureProject,
  projects,
  refreshProjectSessions,
  removeProject,
  setProjectExpanded,
  toggleProjectExpanded,
} from '../stores/projects'
import type { SessionMeta } from '../lib/types'

const keyword = ref('')
const tab = ref<'projects' | 'recent'>('projects')

const currentPath = computed(() => app.state?.workspace ?? '')
const currentName = computed(() => currentPath.value.split('/').filter(Boolean).pop() ?? '—')

const projectList = computed(() => {
  const list = [...projects.list]
  if (currentPath.value && !list.some((p) => p.path === currentPath.value)) {
    list.push({ path: currentPath.value, name: currentName.value, expanded: true })
  }
  return list
})

function sessionsOf(path: string): SessionMeta[] {
  const all = projects.sessionsByPath[path] ?? (path === currentPath.value ? app.sessions : [])
  const q = keyword.value.trim().toLowerCase()
  if (!q) return all
  return all.filter((s) => (s.title ?? '').toLowerCase().includes(q) || s.id.includes(q))
}

const recentFlat = computed(() => {
  const rows: { path: string; name: string; session: SessionMeta }[] = []
  for (const p of projectList.value) {
    for (const s of sessionsOf(p.path)) {
      rows.push({ path: p.path, name: p.name, session: s })
    }
  }
  const q = keyword.value.trim().toLowerCase()
  return q
    ? rows.filter(
        (r) =>
          r.name.toLowerCase().includes(q) ||
          (r.session.title ?? '').toLowerCase().includes(q) ||
          r.session.id.includes(q),
      )
    : rows
})

function relativeTime(ts?: number): string {
  if (!ts) return ''
  const sec = Math.max(0, Math.floor(Date.now() / 1000 - (ts > 1e12 ? ts / 1000 : ts)))
  if (sec < 60) return `${sec}s`
  if (sec < 3600) return `${Math.floor(sec / 60)}m`
  if (sec < 86400) return `${Math.floor(sec / 3600)}h`
  return `${Math.floor(sec / 86400)}d`
}

onMounted(() => {
  for (const p of projects.list) {
    if (p.expanded) void refreshProjectSessions(p.path)
  }
})

async function addProject() {
  await pickAndSwitchWorkspace()
  if (app.state?.workspace) {
    ensureProject(app.state.workspace, { expand: true })
    await refreshProjectSessions(app.state.workspace)
  }
}

/** 点击项目行：只展开/收起，像文件夹 */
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
  if (!window.confirm(`确定删除「${nameOf(path)}」下全部 ${n} 个会话？此操作不可恢复。`)) return
  await ensureWorkspace(path)
  await clearAllSessions()
  await refreshProjectSessions(path)
}

function nameOf(path: string) {
  return path.split('/').filter(Boolean).pop() || path
}

function dropProject(path: string) {
  if (path === currentPath.value) return
  removeProject(path)
}

async function forkHere(id: string) {
  await forkSession(id)
  emit('navigate')
}
</script>

<template>
  <aside class="w-[280px] shrink-0 flex flex-col bg-surface border-r border-line min-h-0">
    <div class="px-3 pt-3 pb-2 border-b border-line">
      <div class="flex items-center gap-1 mb-2.5 px-0.5">
        <button
          class="text-xs font-semibold px-2 py-1 rounded-md"
          :class="tab === 'projects' ? 'text-ink-strong bg-surface-3' : 'text-faint'"
          @click="tab = 'projects'"
        >项目</button>
        <button
          class="text-xs font-semibold px-2 py-1 rounded-md"
          :class="tab === 'recent' ? 'text-ink-strong bg-surface-3' : 'text-faint'"
          @click="tab = 'recent'"
        >会话</button>
        <span class="flex-1" />
        <button
          class="w-[26px] h-[26px] rounded-md border border-line text-muted hover:text-accent grid place-items-center text-sm"
          title="添加项目"
          :disabled="app.running"
          @click="addProject"
        >+</button>
      </div>
      <div class="h-[30px] rounded-lg bg-surface-2 border border-line flex items-center gap-2 px-2.5 text-faint text-xs">
        ⌕
        <input
          v-model="keyword"
          class="bg-transparent outline-none flex-1 text-ink placeholder:text-faint"
          placeholder="搜索项目或会话…"
        />
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-2 py-2">
      <template v-if="tab === 'projects'">
        <div v-for="p in projectList" :key="p.path" class="mb-0.5">
          <div
            class="w-full h-8 flex items-center gap-1.5 px-2 rounded-lg text-[13px] font-medium"
            :class="p.path === currentPath ? 'bg-accent/10 text-ink-strong shadow-[inset_0_0_0_1px_rgba(234,88,12,.2)]' : 'text-ink hover:bg-surface-2'"
            :title="p.path"
          >
            <button
              class="flex-1 min-w-0 h-full flex items-center gap-1.5 text-left disabled:opacity-50"
              :disabled="app.running && p.path !== currentPath"
              @click="onProjectClick(p.path)"
            >
              <span class="w-3.5 text-[9px] text-faint shrink-0">{{ p.expanded ? '▾' : '▸' }}</span>
              <span class="w-[15px] h-3 border-[1.5px] border-accent rounded-[2px] shrink-0 relative opacity-80">
                <span class="absolute -left-px -top-1 w-1.5 h-[3px] border-[1.5px] border-accent border-b-0 rounded-t-[2px]" />
              </span>
              <span class="flex-1 truncate">{{ p.name }}</span>
              <i v-if="p.path === currentPath" class="w-1.5 h-1.5 rounded-full bg-ok shrink-0" title="当前作用域" />
              <span class="font-mono text-[10px] text-faint">{{ sessionsOf(p.path).length }}</span>
            </button>
            <button
              v-if="p.path !== currentPath"
              class="text-faint hover:text-danger text-[11px] px-1 shrink-0"
              title="从列表移除"
              @click="dropProject(p.path)"
            >✕</button>
          </div>

          <div v-if="p.expanded" class="ml-3.5 border-l border-line pl-0 py-1">
            <div class="flex items-center gap-2 px-2 mb-1">
              <button
                class="h-[26px] px-2.5 rounded-md bg-accent/10 text-accent text-[11.5px] font-medium hover:bg-accent/20 disabled:opacity-40"
                :disabled="app.running"
                @click="createSessionUnder(p.path)"
              >+ 新会话</button>
              <button
                v-if="sessionsOf(p.path).length"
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
            <p v-if="sessionsOf(p.path).length === 0" class="px-3 py-2 text-xs text-faint">暂无会话 · 点 + 新建</p>
          </div>
        </div>
        <p v-if="projectList.length === 0" class="text-center text-faint text-xs py-8">点 + 添加项目文件夹</p>
      </template>

      <template v-else>
        <button
          v-for="row in recentFlat"
          :key="`${row.path}:${row.session.id}`"
          class="w-full text-left px-2.5 py-2 rounded-lg mb-0.5"
          :class="row.path === currentPath && row.session.id === app.currentSessionId ? 'bg-surface-3' : 'hover:bg-surface-2'"
          @click="openSession(row.path, row.session.id)"
        >
          <div class="text-[12.5px] text-ink truncate">{{ row.session.title || '未命名会话' }}</div>
          <div class="font-mono text-[10.5px] text-faint mt-0.5">
            {{ row.name }} · {{ relativeTime(row.session.updated_at as number | undefined) }}
          </div>
        </button>
        <p v-if="recentFlat.length === 0" class="text-center text-faint text-xs py-8">还没有会话</p>
      </template>
    </div>

    <div class="border-t border-line px-3.5 py-2.5 text-[11px] text-faint space-y-1">
      <div class="flex justify-between items-center">
        <span>项目 = 文件夹 · 会话在其下</span>
        <span class="text-accent">权限 →</span>
      </div>
      <div class="font-mono text-[10.5px] flex justify-between opacity-80">
        <span class="truncate max-w-[160px]" :title="currentPath">{{ currentName }}</span>
        <span>{{ app.state?.sandbox ? 'sandbox on' : 'sandbox off' }}</span>
      </div>
    </div>
  </aside>
</template>
