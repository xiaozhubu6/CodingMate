<script setup lang="ts">
import { layout, selectLeftTool, toggleChatCollapsed, type LeftTool } from '../stores/layout'

const tools: { id: LeftTool; label: string; title: string }[] = [
  { id: 'project', label: '项目', title: '项目文件' },
  { id: 'sessions', label: '会话', title: '项目与会话' },
  { id: 'changes', label: '更改', title: 'Git 更改' },
]
</script>

<template>
  <nav class="w-12 shrink-0 flex flex-col items-center gap-1 py-2 bg-surface-2 border-r border-line">
    <button
      v-for="tool in tools"
      :key="tool.id"
      class="w-10 h-10 rounded-md grid place-items-center text-[10px] leading-tight"
      :class="
        layout.leftTool === tool.id && !layout.leftCollapsed
          ? 'bg-accent/15 text-accent'
          : 'text-muted hover:text-ink hover:bg-surface-3'
      "
      :title="tool.title"
      :aria-pressed="layout.leftTool === tool.id && !layout.leftCollapsed"
      @click="selectLeftTool(tool.id)"
    >
      <span class="flex flex-col items-center gap-0.5">
        <svg v-if="tool.id === 'project'" class="w-4 h-4" viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M2.5 3.5h4l1.2 1.5H13.5v7.5H2.5V3.5Z" stroke="currentColor" stroke-width="1.2" />
        </svg>
        <svg v-else-if="tool.id === 'sessions'" class="w-4 h-4" viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M3 3.5h10v7.2H6.2L3 13.2V3.5Z" stroke="currentColor" stroke-width="1.2" />
        </svg>
        <svg v-else class="w-4 h-4" viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M5 3.5v9M5 8h6.5M11.5 5.2 14 8l-2.5 2.8" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" />
        </svg>
        <span>{{ tool.label }}</span>
      </span>
    </button>
    <span class="flex-1" />
    <button
      class="w-10 h-10 rounded-md grid place-items-center text-[10px] leading-tight"
      :class="layout.chatCollapsed ? 'text-muted hover:text-ink hover:bg-surface-3' : 'bg-accent/15 text-accent'"
      title="Agent 对话"
      :aria-pressed="!layout.chatCollapsed"
      @click="toggleChatCollapsed"
    >
      <span class="flex flex-col items-center gap-0.5">
        <svg class="w-4 h-4" viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <circle cx="8" cy="6.2" r="2.2" stroke="currentColor" stroke-width="1.2" />
          <path d="M3.8 13c.7-2 2.3-3 4.2-3s3.5 1 4.2 3" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" />
        </svg>
        <span>Agent</span>
      </span>
    </button>
  </nav>
</template>
