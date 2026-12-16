<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { app } from '../stores/app'
import type { ChatItem } from '../lib/types'
import {
  layout,
  resetLayout,
  saveLayout,
  setCommandCollapsed,
  setLayout,
  toggleCommandCollapsed,
} from '../stores/layout'
import SplitHandle from './SplitHandle.vue'

const TERM_TOOLS = new Set(['Bash', 'bash', 'OpsRemoteExec'])

const pinnedId = ref<string | null>(null)
const copied = ref(false)
const scroller = ref<HTMLElement | null>(null)
const stickBottom = ref(true)

const runs = computed(() =>
  app.items.filter((i) => i.kind === 'tool' && TERM_TOOLS.has(i.name ?? '')),
)

const recent = computed(() => runs.value.slice(-12).reverse())

const active = computed<ChatItem | null>(() => {
  if (pinnedId.value) {
    const hit = runs.value.find((t) => t.toolId === pinnedId.value)
    if (hit) return hit
  }
  return runs.value.length ? runs.value[runs.value.length - 1] : null
})

const command = computed(() => {
  const a = active.value?.args ?? {}
  if (active.value?.name === 'OpsRemoteExec') {
    const conn = String(a.connection ?? '')
    const cmd = String(a.command ?? a.cmd ?? '')
    return conn ? `[${conn}] ${cmd}` : cmd
  }
  return String(a.command ?? a.cmd ?? '')
})

const output = computed(() => {
  if (!active.value) return ''
  if (!active.value.done) return active.value.output || '运行中…'
  return active.value.output || ''
})

const exitCode = computed(() => {
  const text = active.value?.output ?? ''
  const m = text.match(/\[exit\s+(-?\d+)\]\s*$/m)
  return m ? Number(m[1]) : null
})

const statusLabel = computed(() => {
  if (!active.value) return '空闲'
  if (!active.value.done) return '运行中'
  if (active.value.isError) return '失败'
  if (exitCode.value !== null && exitCode.value !== 0) return `exit ${exitCode.value}`
  return '完成'
})

watch(
  () => runs.value.map((t) => `${t.toolId}:${t.done}:${(t.output ?? '').length}`).join('|'),
  async () => {
    const last = runs.value[runs.value.length - 1]
    if (!last?.toolId) return
    // 新命令到来：跟到最新；面板保持收起，仅用户点展开才打开
    if (!pinnedId.value || pinnedId.value === last.toolId || last.done === false) {
      pinnedId.value = last.toolId
    }
    if (layout.commandCollapsed) return
    await nextTick()
    if (stickBottom.value && scroller.value) {
      scroller.value.scrollTop = scroller.value.scrollHeight
    }
  },
)

watch(
  () => app.currentSessionId,
  () => {
    pinnedId.value = null
  },
)

function selectRun(toolId?: string) {
  if (!toolId) return
  pinnedId.value = toolId
  setCommandCollapsed(false)
}

function clearView() {
  pinnedId.value = null
}

async function copyOutput() {
  const text = [command.value ? `$ ${command.value}` : '', output.value].filter(Boolean).join('\n')
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    copied.value = true
    window.setTimeout(() => (copied.value = false), 1500)
  } catch {
    /* ignore */
  }
}

function onResize(delta: number) {
  if (layout.commandCollapsed) setCommandCollapsed(false)
  setLayout('commandHeight', layout.commandHeight - delta)
}

function onScroll() {
  const el = scroller.value
  if (!el) return
  stickBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 40
}

function shortCmd(item: ChatItem) {
  const a = item.args ?? {}
  const raw = String(a.command ?? a.cmd ?? item.name ?? '')
  return raw.length > 36 ? `${raw.slice(0, 36)}…` : raw
}

defineExpose({
  showTool(toolId: string) {
    pinnedId.value = toolId
    setCommandCollapsed(false)
  },
})
</script>

<template>
  <section
    class="border-t border-line bg-surface-2 flex flex-col min-h-0 min-w-0 w-full overflow-hidden shrink-0"
    :style="{ height: layout.commandCollapsed ? '32px' : `${layout.commandHeight}px` }"
  >
    <SplitHandle
      v-if="!layout.commandCollapsed"
      axis="y"
      label="调整命令输出高度"
      @drag="onResize"
      @end="saveLayout"
      @reset="resetLayout('commandHeight')"
    />

    <div class="h-8 shrink-0 min-w-0 flex items-center gap-2 px-3 border-b border-line bg-surface overflow-hidden">
      <span class="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-muted shrink-0">
        <i
          class="w-1.5 h-1.5 rounded-full"
          :class="!active
            ? 'bg-faint'
            : !active.done
              ? 'bg-accent animate-pulse'
              : active.isError || (exitCode !== null && exitCode !== 0)
                ? 'bg-danger'
                : 'bg-ok'"
        />
        命令输出
      </span>

      <span
        v-if="active"
        class="font-mono text-[10px] px-1.5 py-0.5 rounded border shrink-0"
        :class="!active.done
          ? 'text-accent border-accent/30 bg-accent/10'
          : active.isError || (exitCode !== null && exitCode !== 0)
            ? 'text-danger border-danger/30 bg-danger/10'
            : 'text-ok border-ok/30 bg-ok/10'"
      >{{ statusLabel }}</span>

      <span v-if="command" class="min-w-0 flex-1 font-mono text-[11px] text-faint truncate" :title="command">
        <b class="text-accent font-medium">$</b> {{ command }}
      </span>
      <span v-else class="flex-1 font-mono text-[11px] text-faint">Bash / 远程命令输出会出现在这里</span>

      <span v-if="runs.length" class="font-mono text-[10px] text-faint shrink-0">{{ runs.length }} 条</span>

      <div class="flex items-center gap-1 shrink-0">
        <button
          class="h-[22px] px-2 rounded-md border border-line text-[11px] text-faint hover:text-ink disabled:opacity-40"
          :disabled="!output && !command"
          @click="copyOutput"
        >{{ copied ? '已复制' : '复制' }}</button>
        <button
          class="h-[22px] px-2 rounded-md border border-line text-[11px] text-faint hover:text-ink disabled:opacity-40"
          :disabled="!pinnedId && !active"
          @click="clearView"
        >取消固定</button>
        <button
          class="h-[22px] px-2 rounded-md border border-line text-[11px] text-faint hover:text-ink"
          @click="toggleCommandCollapsed"
        >{{ layout.commandCollapsed ? '展开 ▸' : '收起 ▾' }}</button>
      </div>
    </div>

    <div v-if="!layout.commandCollapsed" class="flex-1 min-h-0 flex">
      <div
        v-if="recent.length > 1"
        class="w-[168px] shrink-0 border-r border-line overflow-y-auto bg-surface/60"
      >
        <button
          v-for="item in recent"
          :key="item.toolId || item.key"
          class="w-full px-2.5 py-1.5 text-left border-l-2 hover:bg-surface-2"
          :class="item.toolId === active?.toolId ? 'border-accent bg-accent/5' : 'border-transparent'"
          @click="selectRun(item.toolId)"
        >
          <div class="flex items-center gap-1.5">
            <span
              class="w-1.5 h-1.5 rounded-full shrink-0"
              :class="!item.done ? 'bg-accent' : item.isError ? 'bg-danger' : 'bg-ok'"
            />
            <span class="text-[10px] text-faint truncate">{{ item.name === 'OpsRemoteExec' ? '远程' : 'Bash' }}</span>
          </div>
          <div class="mt-0.5 font-mono text-[10.5px] text-muted truncate" :title="shortCmd(item)">{{ shortCmd(item) }}</div>
        </button>
      </div>

      <div class="flex-1 min-w-0 flex flex-col">
        <div
          v-if="!active"
          class="flex-1 grid place-items-center px-6 text-center"
        >
          <div>
            <p class="text-[12px] text-muted">还没有命令输出</p>
            <p class="text-[11px] text-faint mt-1 leading-relaxed">Agent 执行 Bash 或远程 SSH 命令后，结果会落在这里。<br />聊天里点「查看输出 ↓」也可跳转。</p>
          </div>
        </div>
        <template v-else>
          <div
            ref="scroller"
            class="flex-1 overflow-auto px-3.5 py-2.5 font-mono text-[11.5px] leading-relaxed"
            @scroll="onScroll"
          >
            <div v-if="command" class="text-faint mb-2 whitespace-pre">
              <span class="text-accent">$</span> {{ command }}
            </div>
            <pre
              class="whitespace-pre min-w-max"
              :class="active.isError ? 'text-danger' : 'text-muted'"
            >{{ output || '（尚无输出）' }}</pre>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>
