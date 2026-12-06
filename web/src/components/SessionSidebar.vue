<script setup lang="ts">
import { computed, ref } from 'vue'
import { app, forkCurrent, newSession, removeSession, selectSession } from '../stores/app'

const keyword = ref('')
const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return app.sessions
  return app.sessions.filter((s) => (s.title ?? '').toLowerCase().includes(q) || s.id.includes(q))
})
</script>

<template>
  <aside class="w-[248px] shrink-0 flex flex-col bg-surface border-r border-line min-h-0">
    <div class="p-3 pb-2 flex flex-col gap-2">
      <button
        class="h-[30px] rounded-[5px] border border-line-strong bg-accent/10 text-accent font-mono text-xs hover:bg-accent/20 transition-colors"
        @click="newSession"
      >
        ＋ 新会话
      </button>
      <div class="h-7 rounded-[5px] bg-surface-2 border border-line flex items-center gap-1.5 px-2 text-faint font-mono text-[11.5px]">
        ⌕
        <input v-model="keyword" class="bg-transparent outline-none flex-1 text-ink placeholder:text-faint" placeholder="搜索会话…" />
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-2 pb-2">
      <div class="font-mono text-[10.5px] text-faint tracking-widest px-1.5 pt-2 pb-1">会话</div>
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
              title="删除"
              @click.stop="removeSession(s.id)"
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
