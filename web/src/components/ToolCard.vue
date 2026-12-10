<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ChatItem } from '../lib/types'

const props = defineProps<{ item: ChatItem }>()
// 进行中的卡自动展开以便看实时输出；一旦完成自动折叠成单行。
// 用户手动点过之后尊重其选择，不再自动改展开态。
const open = ref(!props.item.done)
const userTouched = ref(false)

watch(
  () => props.item.done,
  (done) => {
    if (done && !userTouched.value) open.value = false
  },
)

function toggle() {
  userTouched.value = true
  open.value = !open.value
}

const summary = computed(() => {
  const a = props.item.args ?? {}
  const pick = (keys: string[]) => {
    for (const k of keys) if (typeof a[k] === 'string' && a[k]) return String(a[k])
    return ''
  }
  return (
    pick(['sql', 'command', 'pattern', 'query', 'path', 'file_path', 'prompt', 'url', 'action', 'selector']) ||
    Object.entries(a).map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`).join(' ').slice(0, 80)
  )
})

const target = computed(() => {
  const a = props.item.args ?? {}
  return String(a.profile ?? a.database ?? a.container ?? a.name ?? a.goal ?? a.workspace ?? '工作区')
})

const isOps = computed(() => (props.item.name ?? '').startsWith('Ops'))
const BROWSER_READ_ACTIONS = ['status', 'snapshot', 'navigate', 'screenshot']
const readOnly = computed(() => {
  // 实时事件带引擎的权威判定（Browser 按 action 区分读写）。
  if (props.item.readOnly !== undefined) return props.item.readOnly ? true : undefined
  // 历史回放没有该标记：Browser 按 action 兜底，其余沿用工具名规则。
  if (props.item.name === 'Browser') {
    const action = String((props.item.args ?? {}).action ?? '')
    return BROWSER_READ_ACTIONS.includes(action) ? true : undefined
  }
  return !props.item.isError && !['Edit', 'Write', 'Bash', 'NotebookEdit'].includes(props.item.name ?? '') && !isOps.value
    ? true
    : undefined
})
</script>

<template>
  <div class="rounded-md border border-line bg-surface max-w-[860px] mb-1.5">
    <button class="w-full h-[34px] px-3 flex items-center gap-2.5 font-mono text-xs text-left" @click="toggle">
      <span class="w-3.5 text-center" :class="item.done ? (item.isError ? 'text-danger' : 'text-ok') : 'text-accent dot-run'">
        {{ item.done ? (item.isError ? '✕' : '✓') : '◉' }}
      </span>
      <span class="text-accent font-semibold">{{ item.name }}</span>
      <span class="text-muted">{{ target }}</span>
      <span class="flex-1 truncate text-[11.5px] text-ink">{{ summary }}</span>
      <span v-if="item.done" class="font-mono text-[10.5px] px-1.5 py-0.5 rounded border"
        :class="item.isError
          ? 'text-danger border-danger/40 bg-red-500/10'
          : readOnly
            ? 'text-ok border-ok/35 bg-ok/10'
            : 'text-warn border-warn/40 bg-warn/10'">
        {{ item.isError ? '错误' : readOnly ? '只读' : '写' }}
      </span>
      <span class="text-faint text-[10px]">{{ open ? '▾' : '▸' }}</span>
    </button>

    <div v-if="open" class="border-t border-line bg-bg rounded-b-md px-3.5 py-2.5">
      <div class="font-mono text-[11.5px] text-faint mb-1.5">参数</div>
      <pre class="font-mono text-[11.5px] text-ink whitespace-pre-wrap break-all">{{ JSON.stringify(item.args, null, 2) }}</pre>
      <template v-if="item.done">
        <div class="font-mono text-[10.5px] text-faint mt-2.5 mb-1.5">结果</div>
        <pre
          class="font-mono text-[11.5px] whitespace-pre-wrap break-all max-h-72 overflow-y-auto"
          :class="item.isError ? 'text-danger' : 'text-muted'"
        >{{ item.output }}</pre>
      </template>
      <div v-else class="font-mono text-[11px] text-accent mt-2">运行中<span class="cursor-blink">▌</span></div>
    </div>
  </div>
</template>
