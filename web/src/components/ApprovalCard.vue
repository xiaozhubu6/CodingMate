<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { ChatItem, Decision } from '../lib/types'
import { decide } from '../stores/app'
import Icon from './Icon.vue'

const props = defineProps<{ item: ChatItem }>()
const remain = ref(600)
const showMore = ref(false)
const showArgs = ref(false)
let timer: number | undefined

const mmss = () => `${String(Math.floor(remain.value / 60)).padStart(2, '0')}:${String(remain.value % 60).padStart(2, '0')}`

const summary = computed(() => {
  const name = props.item.name ?? '工具'
  const a = props.item.args ?? {}
  const pick = (...keys: string[]) => {
    for (const k of keys) {
      const v = a[k]
      if (typeof v === 'string' && v.trim()) return v
    }
    return ''
  }

  if (name === 'Bash' || name === 'bash') {
    return {
      kind: '本地命令',
      target: '工作区',
      verb: '执行 Shell 命令',
      snippet: pick('command', 'cmd'),
    }
  }
  if (name === 'OpsRemoteExec') {
    return {
      kind: '远程命令',
      target: pick('connection') || 'SSH',
      verb: '执行远程命令',
      snippet: pick('command', 'cmd'),
    }
  }
  if (name === 'Edit' || name === 'Write' || name === 'NotebookEdit') {
    return {
      kind: '改文件',
      target: pick('path', 'file_path') || '未知路径',
      verb: name === 'Write' ? '写入文件' : '编辑文件',
      snippet: pick('new_string', 'new', 'content', 'old_string').slice(0, 280),
    }
  }
  if (name === 'OpsSql') {
    return {
      kind: '数据库',
      target: pick('connection') || 'SQL',
      verb: '执行 SQL',
      snippet: pick('sql'),
    }
  }
  if (name.startsWith('Ops')) {
    return {
      kind: '运维操作',
      target: pick('connection', 'profile', 'name', 'container') || name,
      verb: '执行受控写操作',
      snippet: Object.entries(a)
        .slice(0, 4)
        .map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`)
        .join('\n'),
    }
  }
  return {
    kind: '写操作',
    target: name,
    verb: '继续执行',
    snippet: JSON.stringify(a, null, 2).slice(0, 400),
  }
})

const reasonText = computed(() => {
  const t = (props.item.text || '').trim()
  if (!t) return ''
  if (/^写操作需要确认/.test(t)) return ''
  return t
})

const decisionLabel: Record<string, string> = {
  once: '已允许一次',
  session: '已允许本会话',
  always: '已永久允许',
  deny: '已拒绝',
}

async function onDecide(decision: Decision) {
  if (!props.item.approvalId || props.item.decided) return
  showMore.value = false
  await decide(props.item.approvalId, decision)
}

function onDocClick(e: MouseEvent) {
  const el = e.target as HTMLElement | null
  if (!el?.closest('[data-approval-more]')) showMore.value = false
}

onMounted(() => {
  timer = window.setInterval(() => {
    if (remain.value > 0) remain.value -= 1
  }, 1000)
  document.addEventListener('click', onDocClick)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick)
  window.clearInterval(timer)
})
</script>

<template>
  <div
    class="max-w-[560px] mb-3 overflow-hidden rounded-xl border bg-surface"
    :class="item.decided
      ? 'border-line opacity-70'
      : 'border-accent/25 shadow-[0_1px_0_rgb(234_88_12/0.06)]'"
  >
    <!-- 顶条 -->
    <div
      class="flex items-center gap-2 px-3.5 py-2.5 border-b"
      :class="item.decided ? 'border-line bg-surface-2/80' : 'border-accent/15 bg-accent/[0.04]'"
    >
      <span
        class="w-5 h-5 rounded-md grid place-items-center text-[11px] font-semibold"
        :class="item.decided
          ? (item.decision === 'deny' ? 'bg-danger/10 text-danger' : 'bg-ok/10 text-ok')
          : 'bg-accent/15 text-accent'"
      >{{ item.decided ? (item.decision === 'deny' ? '✕' : '✓') : '!' }}</span>
      <div class="min-w-0 flex-1">
        <p class="text-[12.5px] font-medium text-ink-strong leading-none">
          {{ item.decided ? (decisionLabel[item.decision || ''] || '已决策') : '需要你确认' }}
          <span class="text-faint font-normal"> · {{ summary.kind }}</span>
        </p>
      </div>
      <span v-if="!item.decided" class="font-mono text-[10.5px] text-faint shrink-0" title="超时将自动拒绝">
        {{ mmss() }}
      </span>
    </div>

    <!-- 正文：说人话 -->
    <div class="px-3.5 pt-3 pb-1">
      <p class="text-[13px] text-ink leading-relaxed">
        <b class="font-medium text-ink-strong">{{ item.name }}</b>
        <span class="text-muted"> 将在 </span>
        <code class="font-mono text-[12px] text-accent bg-accent/10 px-1 py-0.5 rounded">{{ summary.target }}</code>
        <span class="text-muted">{{ ' ' + summary.verb }}</span>
      </p>
      <p v-if="reasonText" class="mt-1.5 text-[12px] text-muted leading-relaxed">{{ reasonText }}</p>

      <div
        v-if="summary.snippet"
        class="mt-2.5 rounded-lg border border-line bg-bg overflow-hidden"
      >
        <div class="px-2.5 py-1.5 border-b border-line flex items-center gap-2">
          <span class="text-[10px] uppercase tracking-wide text-faint">将执行</span>
          <button
            class="ml-auto text-[10.5px] text-faint hover:text-accent"
            @click="showArgs = !showArgs"
          >{{ showArgs ? '收起参数' : '全部参数' }}</button>
        </div>
        <pre class="px-2.5 py-2 font-mono text-[11.5px] text-muted whitespace-pre-wrap break-all max-h-28 overflow-y-auto">{{ summary.snippet }}</pre>
        <pre
          v-if="showArgs"
          class="px-2.5 pb-2 border-t border-line font-mono text-[11px] text-faint whitespace-pre-wrap break-all max-h-36 overflow-y-auto"
        >{{ JSON.stringify(item.args ?? {}, null, 2) }}</pre>
      </div>
    </div>

    <!-- 动作：主次分明 -->
    <div class="px-3.5 py-3 flex items-center gap-2 flex-wrap">
      <template v-if="!item.decided">
        <button
          class="h-8 px-3.5 rounded-lg text-[12.5px] font-medium bg-accent text-white border border-accent hover:brightness-110"
          @click="onDecide('once')"
        >允许一次</button>
        <button
          class="h-8 px-3 rounded-lg text-[12.5px] text-danger border border-danger/25 bg-danger/[0.03] hover:bg-danger/10"
          @click="onDecide('deny')"
        >拒绝</button>

        <div class="relative ml-auto" data-approval-more>
          <button
            class="h-8 px-2.5 rounded-lg text-[12px] text-faint hover:text-ink border border-transparent hover:border-line"
            @click.stop="showMore = !showMore"
          >更多 ▾</button>
          <div
            v-if="showMore"
            class="absolute right-0 bottom-9 z-20 min-w-[148px] rounded-lg border border-line bg-surface shadow-lg py-1"
          >
            <button
              class="w-full px-3 py-1.5 text-left text-[12px] text-ink hover:bg-surface-2"
              @click="onDecide('session')"
            >本会话允许</button>
            <button
              class="w-full px-3 py-1.5 text-left text-[12px] text-ink hover:bg-surface-2"
              @click="onDecide('always')"
            >永久允许</button>
          </div>
        </div>
      </template>
      <p v-else class="text-[11.5px] text-faint">
        {{ decisionLabel[item.decision || ''] || '已决策' }}
        <span v-if="item.decision && item.decision !== 'deny'"> · 引擎将继续</span>
      </p>
    </div>
  </div>
</template>
