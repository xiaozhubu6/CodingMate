<script setup lang="ts">
import { app } from '../stores/app'
</script>

<template>
  <footer class="h-7 shrink-0 flex items-center gap-3 sm:gap-4 px-3 sm:px-3.5 bg-surface border-t border-line font-mono text-[10.5px] sm:text-[11px] text-muted whitespace-nowrap">
    <span v-if="app.running" class="text-accent inline-flex items-center gap-1.5">
      <i class="w-[7px] h-[7px] rounded-full bg-accent dot-run" />运行中
    </span>
    <span v-else-if="app.pendingApprovalId" class="text-warn inline-flex items-center gap-1.5">
      <i class="w-[7px] h-[7px] rounded-full bg-warn" />等待审批
    </span>
    <span v-else class="inline-flex items-center gap-1.5"><i class="w-[7px] h-[7px] rounded-full bg-faint" />空闲</span>
    <span class="flex-1" />
    <span class="hidden sm:inline">SSE <b :class="app.sseConnected ? 'text-ok' : 'text-danger'" class="font-medium">{{ app.sseConnected ? '已连接' : '断开' }}</b></span>
    <span>tokens <b class="text-ink font-medium">{{ app.inputTokens + app.outputTokens }}</b></span>
    <span>沙箱 <b class="text-ink font-medium">{{ app.state?.sandbox ? '开' : '关' }}</b></span>
  </footer>
</template>
