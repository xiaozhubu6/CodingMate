<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError } from '../lib/api'
import type { UsageStats } from '../lib/types'

const stats = ref<UsageStats | null>(null)
const errorMsg = ref('')
const loading = ref(false)

async function load() {
  loading.value = true
  errorMsg.value = ''
  try {
    stats.value = await api.usageStats()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)

function fmt(n: number | undefined) {
  return (n ?? 0).toLocaleString()
}
</script>

<template>
  <div>
    <div class="flex items-center gap-2 mb-4">
      <p class="text-faint text-[11.5px]">本机全部会话累计消耗的 token。</p>
      <span class="flex-1" />
      <button
        class="h-7 px-2.5 rounded border border-line-strong bg-surface-2 text-muted font-mono text-[11px] hover:text-accent disabled:opacity-50"
        :disabled="loading"
        @click="load"
      >{{ loading ? '刷新中…' : '刷新' }}</button>
    </div>

    <div v-if="errorMsg" class="font-mono text-[11.5px] text-danger mb-3">{{ errorMsg }}</div>

    <div class="rounded-lg border border-line bg-surface-2 px-4 py-5">
      <p class="text-[11px] text-faint mb-1.5">总消耗</p>
      <p class="text-[32px] font-semibold text-ink-strong tabular-nums leading-none">
        {{ fmt(stats?.total.total_tokens) }}
      </p>
      <p class="mt-4 font-mono text-[12.5px] text-muted">
        输入 {{ fmt(stats?.total.input_tokens) }}
        <span class="text-faint mx-2">·</span>
        输出 {{ fmt(stats?.total.output_tokens) }}
      </p>
    </div>
  </div>
</template>
