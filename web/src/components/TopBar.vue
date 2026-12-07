<script setup lang="ts">
import { computed } from 'vue'
import { app } from '../stores/app'
import { openSettings } from '../stores/settings'
import { openPalette } from '../stores/palette'
import { themeUi, toggleTheme } from '../stores/theme'

const projectName = computed(() => app.state?.workspace.split('/').filter(Boolean).pop() ?? '—')
const permLabel: Record<string, string> = {
  read_only: '只读',
  workspace_write: '工作区可写',
  full_access: '全放行',
}
</script>

<template>
  <header
    class="h-[38px] shrink-0 flex items-center gap-3 px-3.5 bg-surface border-b border-line font-mono text-xs"
  >
    <span class="flex gap-[7px]">
      <i class="w-[11px] h-[11px] rounded-full block bg-[#ff5f57]" />
      <i class="w-[11px] h-[11px] rounded-full block bg-[#febc2e]" />
      <i class="w-[11px] h-[11px] rounded-full block bg-[#28c840]" />
    </span>
    <span class="text-ink-strong font-semibold" :title="app.state?.workspace">{{ projectName }}</span>
    <span class="inline-flex items-center gap-1.5 h-[22px] px-2 rounded border border-line-strong bg-surface-2 text-muted text-[11.5px]">
      <span class="text-faint">model</span><b class="text-ink font-medium">{{ app.model?.resolved_model ?? '—' }}</b>
    </span>
    <span class="inline-flex items-center gap-1.5 h-[22px] px-2 rounded border border-line-strong bg-surface-2 text-muted text-[11.5px]">
      <span class="text-faint">perm</span><b class="text-ink font-medium">{{ permLabel[app.state?.permission_mode ?? ''] ?? '—' }}</b>
    </span>
    <span class="flex-1" />
    <span class="flex items-center gap-1.5 text-[11px] text-muted">
      <i
        class="w-[7px] h-[7px] rounded-full block"
        :class="app.sseConnected ? 'bg-ok shadow-[0_0_6px_rgba(63,185,80,.6)]' : 'bg-danger'"
      />
      {{ app.sseConnected ? 'SSE 已连接' : 'SSE 断开' }}
    </span>
    <button
      class="inline-flex items-center justify-center h-[26px] min-w-[26px] px-1.5 rounded font-mono text-[11px] text-muted border border-transparent hover:text-ink hover:bg-surface-2 hover:border-line"
      title="命令面板（⌘K）"
      @click="openPalette()"
    >⌘K</button>
    <button
      class="inline-flex items-center justify-center w-[26px] h-[26px] rounded text-muted border border-transparent hover:text-ink hover:bg-surface-2 hover:border-line"
      :title="themeUi.theme === 'dark' ? '切换到亮色主题' : '切换到深色主题'"
      @click="toggleTheme"
    >{{ themeUi.theme === 'dark' ? '☾' : '☀' }}</button>
    <button
      class="inline-flex items-center justify-center w-[26px] h-[26px] rounded text-muted border border-transparent hover:text-ink hover:bg-surface-2 hover:border-line"
      title="设置（⌘,）"
      @click="openSettings()"
    >⚙</button>
  </header>
</template>
