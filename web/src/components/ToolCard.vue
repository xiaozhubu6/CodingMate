<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ChatItem } from '../lib/types'
import Icon from './Icon.vue'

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
    pick(['sql', 'command', 'pattern', 'query', 'path', 'file_path', 'prompt', 'url']) ||
    Object.entries(a).map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`).join(' ').slice(0, 80)
  )
})

const target = computed(() => {
  const a = props.item.args ?? {}
  return String(a.profile ?? a.database ?? a.container ?? a.name ?? a.workspace ?? '工作区')
})

const isOps = computed(() => (props.item.name ?? '').startsWith('Ops'))
const readOnly = computed(() => !props.item.isError && !['Edit', 'Write', 'Bash', 'NotebookEdit'].includes(props.item.name ?? '') && !isOps ? true : undefined)
</script>

<template>
  <div class="rounded-lg border border-line bg-surface mb-1.5 overflow-hidden transition-colors" :class="open ? 'border-line-strong' : 'hover:border-line-strong/80'">
    <button
      class="w-full min-h-[38px] px-3 py-1.5 flex items-center gap-2 font-mono text-xs text-left"
      :aria-expanded="open"
      @click="toggle"
    >
      <span
        class="w-[18px] h-[18px] rounded-full grid place-items-center shrink-0"
        :class="item.done
          ? item.isError ? 'text-danger bg-danger/10' : 'text-ok bg-ok/10'
          : 'text-accent bg-accent/10 dot-run'"
      >
        <Icon :name="item.done ? (item.isError ? 'x' : 'check') : 'activity'" :size="11" :stroke-width="2.2" />
      </span>
      <span class="text-accent font-semibold shrink-0 text-[11.5px]">{{ item.name }}</span>
      <span class="text-muted hidden md:inline truncate max-w-[150px]">{{ target }}</span>
      <span class="flex-1 min-w-0 truncate text-[11px] text-muted">{{ summary }}</span>
      <span
        v-if="item.done"
        class="font-mono text-[10px] px-1.5 py-0.5 rounded border shrink-0"
        :class="item.isError
          ? 'text-danger border-danger/40 bg-danger/10'
          : readOnly
            ? 'text-ok border-ok/35 bg-ok/10'
            : 'text-warn border-warn/40 bg-warn/10'"
      >
        {{ item.isError ? '错误' : readOnly ? '只读' : '写' }}
      </span>
      <span class="text-faint shrink-0 transition-transform" :class="open ? 'rotate-180' : ''">
        <Icon name="chevron-down" :size="13" />
      </span>
    </button>

    <div v-if="open" class="border-t border-line bg-bg/60 px-3.5 py-3">
      <div class="font-mono text-[10.5px] uppercase tracking-wider text-faint mb-1.5">参数</div>
      <pre class="font-mono text-[11.5px] leading-5 text-ink whitespace-pre-wrap break-all">{{ JSON.stringify(item.args, null, 2) }}</pre>
      <template v-if="item.done">
        <div class="font-mono text-[10.5px] uppercase tracking-wider text-faint mt-3 mb-1.5">结果</div>
        <pre
          class="font-mono text-[11.5px] leading-5 whitespace-pre-wrap break-all max-h-72 overflow-y-auto"
          :class="item.isError ? 'text-danger' : 'text-muted'"
        >{{ item.output }}</pre>
      </template>
      <div v-else class="font-mono text-[11px] text-accent mt-2">运行中<span class="cursor-blink">▌</span></div>
    </div>
  </div>
</template>
