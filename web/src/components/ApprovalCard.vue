<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import type { ChatItem, Decision } from '../lib/types'
import { decide } from '../stores/app'
import Icon from './Icon.vue'

defineProps<{ item: ChatItem }>()
// 服务端 600 秒无决策自动 deny，前端做同长度倒计时提示。
const remain = ref(600)
let timer: number | undefined
onMounted(() => {
  timer = window.setInterval(() => {
    if (remain.value > 0) remain.value -= 1
  }, 1000)
})
onBeforeUnmount(() => window.clearInterval(timer))

const mmss = () => `${String(Math.floor(remain.value / 60)).padStart(2, '0')}:${String(remain.value % 60).padStart(2, '0')}`

const choices: { decision: Decision; label: string; primary?: boolean; danger?: boolean }[] = [
  { decision: 'once', label: '允许一次', primary: true },
  { decision: 'session', label: '本会话允许' },
  { decision: 'always', label: '永久（令牌）' },
  { decision: 'deny', label: '拒绝', danger: true },
]
</script>

<template>
  <div
    class="rounded-xl border border-warn/45 border-l-[3px] bg-warn/[0.06] mb-1.5 overflow-hidden transition-opacity"
    :class="item.decided ? 'opacity-60' : ''"
  >
    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 px-3.5 pt-3 font-mono text-xs">
      <span class="text-warn"><Icon name="alert" :size="15" /></span>
      <span class="text-ink-strong font-semibold">需要审批 · 写操作</span>
      <span v-if="!item.decided" class="ml-auto inline-flex items-center gap-1 text-warn text-[11px]">
        <Icon name="clock" :size="12" />
        超时自动拒绝 · {{ mmss() }}
      </span>
      <span v-else class="ml-auto text-muted text-[11px]">已决策：{{ item.decision }}</span>
    </div>
    <p class="px-3.5 pt-2 text-muted text-xs leading-5">
      <b class="text-ink font-semibold">{{ item.name }}</b> 请求执行受控操作，引擎已暂停，决策后自动继续。
    </p>
    <pre class="font-mono text-[11px] leading-5 text-ink whitespace-pre-wrap break-all mx-3.5 mt-2.5 p-2.5 rounded-lg bg-surface/80 border border-line">{{ JSON.stringify(item.args, null, 2) }}</pre>
    <p v-if="item.text" class="px-3.5 pt-2 text-[11.5px] leading-5 text-faint">{{ item.text }}</p>
    <div class="flex flex-wrap items-center gap-2 px-3.5 py-3">
      <template v-if="!item.decided">
        <button
          v-for="c in choices"
          :key="c.decision"
          class="h-8 px-3.5 rounded-lg font-mono text-[11.5px] border transition-all active:scale-[.98]"
          :class="c.primary
            ? 'bg-warn border-warn text-[#1a1405] font-semibold hover:brightness-110'
            : c.danger
              ? 'text-danger border-danger/45 bg-danger/10 hover:bg-danger/20'
              : 'bg-surface-2 border-line-strong text-ink hover:border-accent/50'"
          @click="decide(item.approvalId!, c.decision)"
        >{{ c.label }}</button>
      </template>
      <span v-else class="font-mono text-[10.5px] text-faint">该审批已结束</span>
    </div>
  </div>
</template>
