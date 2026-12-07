<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  app,
  clearAllSessions,
  forkSession,
  newSession,
  pickAndSwitchWorkspace,
  removeSession,
  selectSession,
} from '../stores/app'
import Icon from './Icon.vue'

const emit = defineEmits<{
  (e: 'navigate'): void
  (e: 'close'): void
}>()

const keyword = ref('')
const menuOpen = ref(false)
const projectName = computed(() => app.state?.workspace.split('/').filter(Boolean).pop() ?? '—')

const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return app.sessions
  return app.sessions.filter((s) => (s.title ?? '').toLowerCase().includes(q) || s.id.includes(q))
})

function sessionTime(createdAt?: number): string {
  if (!createdAt) return ''
  const ms = createdAt < 1_000_000_000_000 ? createdAt * 1000 : createdAt
  const date = new Date(ms)
  if (Number.isNaN(date.getTime())) return ''
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const thatDay = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  const days = Math.round((today - thatDay) / 86_400_000)
  const hhmm = `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
  if (days <= 0) return hhmm
  if (days === 1) return '昨天'
  if (date.getFullYear() === now.getFullYear()) return `${date.getMonth() + 1}月${date.getDate()}日`
  return `${date.getFullYear()}/${date.getMonth() + 1}/${date.getDate()}`
}

async function openSession(id: string) {
  await selectSession(id)
  emit('navigate')
}

async function createHere() {
  menuOpen.value = false
  await newSession()
  emit('navigate')
}

async function createInPickedWorkspace() {
  menuOpen.value = false
  // 先可视化选工作区，再在新工作区里开空白会话。
  await pickAndSwitchWorkspace()
  await newSession()
  emit('navigate')
}

async function clearAll() {
  if (!window.confirm(`确定删除当前工作区的全部 ${app.sessions.length} 个历史会话？此操作不可恢复。`)) return
  await clearAllSessions()
}

// ✕ 表示删除整个会话（不是清空消息）；当前会话删除后会自动开一个空白会话。
async function removeOne(id: string, title: string) {
  if (!window.confirm(`删除会话「${title || '未命名会话'}」？此操作不可恢复。`)) return
  await removeSession(id)
}

async function forkHere(id: string) {
  await forkSession(id)
  emit('navigate')
}
</script>

<template>
  <aside class="w-[268px] shrink-0 flex flex-col bg-surface border-r border-line min-h-0">
    <!-- 当前工作区：点击可视化切换，不要求手输路径 -->
    <div class="flex items-center gap-1.5 px-3 pt-3">
      <button
        class="group min-w-0 flex-1 h-[46px] rounded-lg border border-line bg-surface-2/70 hover:border-line-strong hover:bg-surface-2 px-2.5 flex items-center gap-2.5 text-left transition-colors"
        title="选择工作区文件夹"
        @click="pickAndSwitchWorkspace"
      >
        <span class="w-7 h-7 rounded-md grid place-items-center bg-accent/10 border border-accent/20 text-accent shrink-0">
          <Icon name="folder" :size="15" />
        </span>
        <span class="flex-1 min-w-0">
          <span class="block text-[12.5px] font-medium text-ink-strong truncate">{{ projectName }}</span>
          <span class="block text-[10px] text-faint font-mono truncate mt-0.5">{{ app.state?.workspace }}</span>
        </span>
        <span class="text-faint group-hover:text-accent transition-colors shrink-0" title="切换工作区">
          <Icon name="chevron-right" :size="13" />
        </span>
      </button>
      <button class="icon-button lg:hidden" aria-label="关闭会话侧栏" @click="emit('close')">
        <Icon name="x" :size="17" />
      </button>
    </div>

    <div class="p-3 pb-2 flex flex-col gap-2">
      <div class="relative">
        <button
          class="w-full h-9 rounded-lg border border-accent/30 bg-accent/10 text-accent text-[12.5px] font-medium inline-flex items-center justify-center gap-1.5 hover:bg-accent/20 hover:border-accent/45 active:scale-[.99] transition-all"
          @click="menuOpen = !menuOpen"
        >
          <Icon name="plus" :size="15" />
          新会话
          <Icon name="chevron-down" :size="12" class="opacity-70" :class="menuOpen ? 'rotate-180' : ''" />
        </button>
        <template v-if="menuOpen">
          <!-- 透明遮罩：点击菜单外任意处关闭 -->
          <div class="fixed inset-0 z-10" @click="menuOpen = false" />
          <div
            class="pop-in absolute z-20 top-[40px] left-0 right-0 rounded-lg border border-line-strong bg-surface-3 shadow-2xl py-1"
          >
            <button class="w-full text-left px-3 py-2 text-[12px] text-ink hover:bg-surface-2 transition-colors" @click="createHere">
              当前工作区新建
            </button>
            <button class="w-full text-left px-3 py-2 text-[12px] text-ink hover:bg-surface-2 transition-colors" @click="createInPickedWorkspace">
              选择工作区新建…
            </button>
          </div>
        </template>
      </div>

      <label class="h-8 rounded-lg bg-surface-2/70 border border-line focus-within:border-accent/45 flex items-center gap-2 px-2.5 text-faint transition-colors">
        <Icon name="search" :size="13" />
        <input
          v-model="keyword"
          class="bg-transparent outline-none flex-1 min-w-0 text-[12px] text-ink placeholder:text-faint"
          placeholder="搜索会话…"
        />
        <button v-if="keyword" class="text-faint hover:text-ink" aria-label="清空搜索" @click="keyword = ''">
          <Icon name="x" :size="12" />
        </button>
      </label>
    </div>

    <div class="flex-1 overflow-y-auto px-2.5 pb-2">
      <div class="font-mono text-[10.5px] text-faint tracking-widest px-1.5 pt-1.5 pb-1.5 flex items-center">
        <span>会话</span>
        <span class="ml-1.5 rounded bg-surface-2 px-1.5 py-px text-[9.5px] tracking-normal">{{ app.sessions.length }}</span>
        <span class="flex-1" />
        <button
          v-if="app.sessions.length"
          class="text-faint hover:text-danger font-mono normal-case tracking-normal transition-colors disabled:opacity-40"
          :disabled="app.running"
          title="删除当前工作区全部历史会话"
          @click="clearAll"
        >删除全部</button>
      </div>

      <div
        v-for="s in filtered"
        :key="s.id"
        role="button"
        tabindex="0"
        class="group relative rounded-lg px-2.5 py-2 mb-0.5 border cursor-pointer transition-colors outline-none focus-visible:border-accent/50"
        :class="s.id === app.currentSessionId
          ? 'bg-surface-3/90 border-line-strong shadow-sm'
          : 'border-transparent hover:bg-surface-2/80'"
        :aria-current="s.id === app.currentSessionId ? 'page' : undefined"
        @click="openSession(s.id)"
        @keydown.enter.prevent="openSession(s.id)"
        @keydown.space.prevent="openSession(s.id)"
      >
        <span
          v-if="s.id === app.currentSessionId"
          class="absolute left-0 top-2.5 bottom-2.5 w-[2px] rounded-full bg-accent"
        />
        <div class="flex items-center gap-1 pl-0.5">
          <span class="text-[12.5px] leading-5 text-ink truncate flex-1" :class="s.id === app.currentSessionId ? 'text-ink-strong font-medium' : ''">
            {{ s.title || '未命名会话' }}
          </span>
          <span class="flex items-center gap-0.5 shrink-0 opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 max-lg:opacity-100 transition-opacity">
            <button
              class="icon-button !h-6 !w-6 hover:!text-violet"
              :disabled="app.running"
              title="fork 此会话"
              aria-label="fork 此会话"
              @click.stop="forkHere(s.id)"
            >
              <Icon name="fork" :size="12" />
            </button>
            <button
              class="icon-button !h-6 !w-6 hover:!text-danger"
              :disabled="app.running"
              title="删除会话"
              aria-label="删除会话"
              @click.stop="removeOne(s.id, s.title)"
            >
              <Icon name="trash" :size="12" />
            </button>
          </span>
        </div>
        <div class="flex items-center gap-1.5 pl-0.5 mt-0.5 font-mono text-[10px] text-faint">
          <span>{{ sessionTime(s.created_at) || '历史会话' }}</span>
          <span class="w-0.5 h-0.5 rounded-full bg-faint/70" />
          <span class="truncate">{{ s.id.slice(0, 8) }}</span>
        </div>
      </div>

      <div v-if="filtered.length === 0" class="px-3 py-10 text-center">
        <div class="w-9 h-9 mx-auto mb-2.5 rounded-lg bg-surface-2 border border-line grid place-items-center text-faint">
          <Icon :name="keyword ? 'search' : 'sparkles'" :size="16" />
        </div>
        <p class="text-muted text-xs">{{ keyword ? '没有匹配的会话' : '还没有历史会话' }}</p>
        <p class="text-faint text-[11px] mt-1">{{ keyword ? '试试标题或会话 ID' : '新建一个会话开始任务' }}</p>
      </div>
    </div>

    <div class="border-t border-line px-3.5 py-2.5 font-mono text-[10.5px] text-muted flex justify-between">
      <span class="inline-flex items-center gap-1.5">
        <i class="w-1.5 h-1.5 rounded-full bg-ok/80" />本地回环 · 127.0.0.1
      </span>
      <span class="text-faint">v0.1</span>
    </div>
  </aside>
</template>
