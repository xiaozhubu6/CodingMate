<script setup lang="ts">
import { computed } from 'vue'
import { app } from '../stores/app'
import { openSettings } from '../stores/settings'
import { openPalette } from '../stores/palette'
import { themeUi, toggleTheme } from '../stores/theme'
import Icon from './Icon.vue'

defineEmits<{ (e: 'toggle-sidebar'): void }>()

const projectName = computed(() => app.state?.workspace.split('/').filter(Boolean).pop() ?? '—')
const permLabel: Record<string, string> = {
  read_only: '只读',
  workspace_write: '工作区可写',
  full_access: '全放行',
}
</script>

<template>
  <header
    class="h-11 shrink-0 flex items-center gap-1.5 sm:gap-2.5 px-2.5 sm:px-3.5 bg-surface border-b border-line font-mono text-xs"
  >
    <button class="icon-button" title="切换会话侧栏（⌘B）" aria-label="切换会话侧栏" @click="$emit('toggle-sidebar')">
      <Icon name="panel-left" :size="16" />
    </button>

    <span class="hidden sm:flex gap-[7px] mr-0.5" aria-hidden="true">
      <i class="w-[11px] h-[11px] rounded-full block bg-[#ff5f57]" />
      <i class="w-[11px] h-[11px] rounded-full block bg-[#febc2e]" />
      <i class="w-[11px] h-[11px] rounded-full block bg-[#28c840]" />
    </span>

    <span class="min-w-0 max-w-[120px] sm:max-w-[190px] truncate text-ink-strong font-semibold" :title="app.state?.workspace">
      {{ projectName }}
    </span>

    <button
      class="pill-button hidden md:inline-flex max-w-[230px]"
      :title="`模型：${app.model?.resolved_model ?? '—'}（点击设置）`"
      @click="openSettings('models')"
    >
      <Icon name="cpu" :size="12" class="text-faint" />
      <span class="text-faint hidden xl:inline">model</span>
      <b class="min-w-0 truncate text-ink font-medium">{{ app.model?.resolved_model ?? '—' }}</b>
    </button>

    <button
      class="pill-button hidden lg:inline-flex"
      title="权限模式（点击设置）"
      @click="openSettings('permissions')"
    >
      <Icon name="shield" :size="12" class="text-faint" />
      <span class="text-faint hidden xl:inline">perm</span>
      <b class="text-ink font-medium">{{ permLabel[app.state?.permission_mode ?? ''] ?? '—' }}</b>
    </button>

    <span class="flex-1" />

    <span class="flex items-center gap-1.5 text-[11px] text-muted shrink-0" :title="app.sseConnected ? '实时事件已连接' : '实时事件已断开，正在重连'">
      <i
        class="w-[7px] h-[7px] rounded-full block"
        :class="app.sseConnected ? 'bg-ok shadow-[0_0_6px_rgba(63,185,80,.55)]' : 'bg-danger dot-run'"
      />
      <span class="hidden lg:inline">{{ app.sseConnected ? 'SSE 已连接' : 'SSE 断开' }}</span>
    </span>

    <button
      class="icon-button sm:w-auto sm:px-2"
      title="命令面板（⌘K）"
      aria-label="打开命令面板"
      @click="openPalette()"
    >
      <Icon name="search" :size="15" class="sm:hidden" />
      <span class="hidden sm:inline text-[11px] text-muted">⌘K</span>
    </button>

    <button
      class="icon-button"
      :title="themeUi.theme === 'dark' ? '切换到亮色主题' : '切换到深色主题'"
      :aria-label="themeUi.theme === 'dark' ? '切换到亮色主题' : '切换到深色主题'"
      @click="toggleTheme"
    >
      <Icon :name="themeUi.theme === 'dark' ? 'sun' : 'moon'" :size="16" />
    </button>

    <button class="icon-button" title="设置（⌘,）" aria-label="打开设置" @click="openSettings()">
      <Icon name="settings" :size="16" />
    </button>
  </header>
</template>
