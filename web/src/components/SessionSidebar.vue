<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  app,
  clearAllSessions,
  forkCurrent,
  newSession,
  pickAndSwitchWorkspace,
  removeSession,
  selectSession,
} from '../stores/app'

const keyword = ref('')
const menuOpen = ref(false)
const projectName = computed(() => app.state?.workspace.split('/').filter(Boolean).pop() ?? '—')

const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return app.sessions
  return app.sessions.filter((s) => (s.title ?? '').toLowerCase().includes(q) || s.id.includes(q))
})

async function createHere() {
  menuOpen.value = false
  await newSession()
}

async function createInPickedWorkspace() {
  menuOpen.value = false
  // 先可视化选工作区，再在新工作区里开空白会话。
  await pickAndSwitchWorkspace()
  await newSession()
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
</script>

<template>
  <aside class="w-[248px] shrink-0 flex flex-col bg-surface border-r border-line min-h-0">
    <!-- 当前工作区：点击可视化切换，不要求手输路径 -->
    <button
      class="mx-3 mt-3 h-9 rounded-[5px] border border-line bg-surface-2 hover:border-line-strong px-2.5 flex items-center gap-2 text-left"
      title="选择工作区文件夹"
      @click="pickAndSwitchWorkspace"
    >
      <span class="text-accent font-mono text-xs">⛁</span>
      <span class="flex-1 min-w-0">
        <span class="block text-[12.5px] text-ink-strong truncate">{{ projectName }}</span>
        <span class="block text-[10px] text-faint font-mono truncate">{{ app.state?.workspace }}</span>
      </span>
      <span class="text-faint text-[10px] font-mono shrink-0">切换</span>
    </button>

    <div class="p-3 pb-2 flex flex-col gap-2">
      <div class="relative">
        <button
          class="w-full h-[30px] rounded-[5px] border border-line-strong bg-accent/10 text-accent font-mono text-xs hover:bg-accent/20 transition-colors"
          @click="menuOpen = !menuOpen"
        >＋ 新会话 ▾</button>
        <template v-if="menuOpen">
          <!-- 透明遮罩：点击菜单外任意处关闭 -->
          <div class="fixed inset-0 z-10" @click="menuOpen = false" />
          <div
            class="absolute z-20 top-[34px] left-0 right-0 rounded-md border border-line-strong bg-surface-3 shadow-lg py-1"
          >
          <button class="w-full text-left px-3 py-2 text-[12px] text-ink hover:bg-surface-2" @click="createHere">
            当前工作区新建
          </button>
          <button class="w-full text-left px-3 py-2 text-[12px] text-ink hover:bg-surface-2" @click="createInPickedWorkspace">
            选择工作区新建…
          </button>
          </div>
        </template>
      </div>
      <div class="h-7 rounded-[5px] bg-surface-2 border border-line flex items-center gap-1.5 px-2 text-faint font-mono text-[11.5px]">
        ⌕
        <input v-model="keyword" class="bg-transparent outline-none flex-1 text-ink placeholder:text-faint" placeholder="搜索会话…" />
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-2 pb-2">
      <div class="font-mono text-[10.5px] text-faint tracking-widest px-1.5 pt-1 pb-1 flex items-center">
        <span>会话</span>
        <span class="flex-1" />
        <button
          v-if="app.sessions.length"
          class="text-faint hover:text-danger font-mono normal-case tracking-normal"
          title="删除当前工作区全部历史会话"
          @click="clearAll"
        >删除全部</button>
      </div>
      <div
        v-for="s in filtered"
        :key="s.id"
        class="group rounded-[5px] px-2.5 py-2 border border-transparent cursor-pointer"
        :class="s.id === app.currentSessionId ? 'bg-surface-3 border-line-strong' : 'hover:bg-surface-2'"
        @click="selectSession(s.id)"
      >
        <div class="flex items-center gap-1">
          <span class="text-[12.5px] text-ink truncate flex-1">{{ s.title || '未命名会话' }}</span>
          <span class="hidden group-hover:flex gap-1 font-mono text-[11px]">
            <button
              class="text-faint hover:text-violet disabled:opacity-30"
              :disabled="app.running"
              title="fork 分支"
              @click.stop="forkCurrent"
            >⑂</button>
            <button
              class="text-faint hover:text-danger disabled:opacity-30"
              :disabled="app.running"
              title="删除会话"
              @click.stop="removeOne(s.id, s.title)"
            >✕</button>
          </span>
        </div>
        <div class="font-mono text-[10.5px] text-faint mt-[3px]">{{ s.id.slice(0, 8) }}</div>
      </div>
      <div v-if="filtered.length === 0" class="px-2 py-6 text-center text-faint text-xs">暂无会话</div>
    </div>

    <div class="border-t border-line px-3 py-2.5 font-mono text-[11px] text-muted flex justify-between">
      <span>● 本地回环 · 127.0.0.1</span>
      <span>v0.1</span>
    </div>
  </aside>
</template>
