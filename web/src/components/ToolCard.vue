<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ChatItem } from '../lib/types'
import Icon from './Icon.vue'

const props = defineProps<{ item: ChatItem }>()
const emit = defineEmits<{ jump: [toolId: string] }>()

// 默认折叠成步骤行；运行中展开；用户点过之后不再自动改。
const open = ref(false)
const userTouched = ref(false)

watch(
  () => props.item.done,
  (done) => {
    if (!done && !userTouched.value) open.value = false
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
  const raw =
    pick(['sql', 'command', 'pattern', 'query', 'path', 'file_path', 'prompt', 'url', 'action', 'selector']) ||
    Object.entries(a)
      .map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`)
      .join(' ')
  return raw.length > 72 ? `${raw.slice(0, 72)}…` : raw
})

const pathHint = computed(() => {
  const a = props.item.args ?? {}
  const p = String(a.path ?? a.file_path ?? '')
  return p
})

const isOps = computed(() => (props.item.name ?? '').startsWith('Ops'))
const BROWSER_READ_ACTIONS = ['status', 'snapshot', 'screenshot']
const readOnly = computed(() => {
  if (props.item.readOnly !== undefined) return props.item.readOnly ? true : undefined
  if (props.item.name === 'Browser') {
    const action = String((props.item.args ?? {}).action ?? '')
    return BROWSER_READ_ACTIONS.includes(action) ? true : undefined
  }
  return !props.item.isError && !['Edit', 'Write', 'Bash', 'NotebookEdit'].includes(props.item.name ?? '') && !isOps.value
    ? true
    : undefined
})

async function copyPath() {
  if (!pathHint.value) return
  try {
    await navigator.clipboard.writeText(pathHint.value)
  } catch {
    /* ignore */
  }
}
</script>

<template>
  <div class="max-w-[640px] mb-0.5">
    <div
      class="grid grid-cols-[18px_minmax(52px,88px)_minmax(0,1fr)_auto] gap-2 items-center px-2 py-1.5 rounded-lg hover:bg-surface-2/80 cursor-pointer"
      @click="toggle"
    >
      <span
        class="w-4 h-4 rounded-full grid place-items-center text-[9px]"
        :class="item.done
          ? (item.isError ? 'bg-danger/15 text-danger' : 'bg-ok/15 text-ok')
          : 'bg-accent/15 text-accent dot-run'"
      >{{ item.done ? (item.isError ? '✕' : '✓') : '·' }}</span>

      <span class="font-mono text-[11px] font-medium text-accent truncate">{{ item.name }}</span>

      <div class="min-w-0 flex items-center gap-1.5">
        <code class="min-w-0 truncate text-[12px] text-muted font-mono">{{ summary }}</code>
        <button
          v-if="item.toolId && item.done && (item.name === 'Bash' || item.name === 'OpsRemoteExec')"
          class="shrink-0 text-[10.5px] text-accent hover:underline"
          @click.stop="emit('jump', item.toolId!)"
        >查看输出 ↓</button>
      </div>

      <div class="flex items-center gap-1.5 shrink-0" @click.stop>
        <button
          v-if="pathHint"
          class="text-[10px] text-faint hover:text-accent px-1"
          title="复制路径"
          @click="copyPath"
        >⧉</button>
        <span
          v-if="item.done"
          class="font-mono text-[10px] px-1.5 py-0.5 rounded border"
          :class="item.isError
            ? 'text-danger border-danger/30 bg-danger/10'
            : readOnly
              ? 'text-ok border-ok/30 bg-ok/10'
              : 'text-warn border-warn/30 bg-warn/10'"
        >{{ item.isError ? '错误' : readOnly ? '只读' : '写' }}</span>
        <span class="text-faint text-[10px] w-3 text-center">{{ open ? '▾' : '▸' }}</span>
      </div>
    </div>

    <div v-if="open" class="ml-[26px] mb-1.5 rounded-lg border border-line bg-surface overflow-hidden">
      <div class="px-3 py-2 border-b border-line flex items-center gap-2">
        <span class="text-[10.5px] text-faint uppercase tracking-wide">参数</span>
        <button
          v-if="pathHint"
          class="ml-auto text-[10.5px] text-accent hover:underline"
          @click="copyPath"
        >复制路径</button>
      </div>
      <pre class="px-3 py-2 font-mono text-[11px] text-muted whitespace-pre-wrap break-all max-h-40 overflow-y-auto">{{ JSON.stringify(item.args, null, 2) }}</pre>
      <template v-if="item.done && item.output">
        <div class="px-3 py-1.5 border-t border-line text-[10.5px] text-faint uppercase tracking-wide">结果</div>
        <pre
          class="px-3 pb-2.5 font-mono text-[11px] whitespace-pre-wrap break-all max-h-48 overflow-y-auto"
          :class="item.isError ? 'text-danger' : 'text-muted'"
        >{{ item.output }}</pre>
      </template>
      <div v-else-if="!item.done" class="px-3 py-2 border-t border-line font-mono text-[11px] text-accent">
        运行中<span class="cursor-blink">▌</span>
      </div>
    </div>
  </div>
</template>
