<script setup lang="ts">
import { app } from '../stores/app'
import { editor } from '../stores/editor'
</script>

<template>
  <footer class="h-6 shrink-0 flex items-center gap-3 px-3 bg-surface border-t border-line font-mono text-[11px] text-muted">
    <span v-if="app.running" class="text-accent inline-flex items-center gap-1.5">
      <i class="w-[7px] h-[7px] rounded-full bg-accent dot-run" />turn 运行中
    </span>
    <span v-else-if="app.pendingApprovalId" class="text-accent inline-flex items-center gap-1.5">
      <i class="w-[7px] h-[7px] rounded-full bg-accent" />等待确认
    </span>
    <span v-else class="inline-flex items-center gap-1.5"><i class="w-[7px] h-[7px] rounded-full bg-faint" />空闲</span>
    <span v-if="editor.activePath" class="truncate max-w-[40%] text-faint" :title="editor.activePath">{{ editor.activePath }}</span>
    <span class="flex-1" />
    <span>SSE <b :class="app.sseConnected ? 'text-ok' : 'text-danger'" class="font-medium">{{ app.sseConnected ? '已连接' : '断开' }}</b></span>
    <span title="当前上下文估算（字符÷4）">
      上下文
      <b class="text-ink font-medium">{{ app.contextTokens == null ? '—' : app.contextTokens.toLocaleString() }}</b>
    </span>
    <span title="会话累计用量（输入 / 输出）">
      in/out
      <b class="text-ink font-medium">{{ app.inputTokens.toLocaleString() }}</b>
      <span class="text-faint">/</span>
      <b class="text-ink font-medium">{{ app.outputTokens.toLocaleString() }}</b>
    </span>
    <span>沙箱 <b class="text-ink font-medium">{{ app.state?.sandbox ? '开' : '关' }}</b></span>
  </footer>
</template>
