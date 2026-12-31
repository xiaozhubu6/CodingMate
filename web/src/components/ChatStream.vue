<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { app, reloadCurrentSession, refreshTokenStats, sendMessage, stopTurn } from '../stores/app'
import { needsModelSetup } from '../lib/modelSetup'
import { showModelGuide } from '../stores/modelGuide'
import { api, ApiError } from '../lib/api'
import ToolCard from './ToolCard.vue'
import ApprovalCard from './ApprovalCard.vue'
import MarkdownText from './MarkdownText.vue'
import MateBot from './MateBot.vue'
import CommandOutput from './CommandOutput.vue'

const draft = ref('')
const scroller = ref<HTMLElement | null>(null)
const compacting = ref(false)
const compactMsg = ref('')
const commandOut = ref<{ showTool: (id: string) => void } | null>(null)

async function submit() {
  const text = draft.value
  if (!text.trim() || app.running) return
  if (needsModelSetup(app.model)) {
    showModelGuide()
    return
  }
  draft.value = ''
  await sendMessage(text)
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}

async function compact() {
  if (app.running || compacting.value) return
  compacting.value = true
  compactMsg.value = ''
  try {
    const r = await api.compactSession()
    await reloadCurrentSession()
    await refreshTokenStats()
    if (r.unchanged) {
      compactMsg.value = '上下文已较短，无需压缩'
    } else if (r.summarized) {
      compactMsg.value = `已摘要压缩：${r.before_tokens.toLocaleString()} → ${r.after_tokens.toLocaleString()}`
    } else {
      compactMsg.value = `已裁剪工具输出：${r.before_tokens.toLocaleString()} → ${r.after_tokens.toLocaleString()}`
    }
  } catch (err) {
    compactMsg.value = err instanceof ApiError ? err.message : '压缩失败'
  } finally {
    compacting.value = false
    setTimeout(() => (compactMsg.value = ''), 4500)
  }
}

let stickToBottom = true
watch(
  () => app.items.map((i) => (i.text ?? '') + (i.output ?? '')).join('|'),
  async () => {
    await nextTick()
    const el = scroller.value
    if (el && stickToBottom) el.scrollTop = el.scrollHeight
  },
)
watch(
  () => app.currentSessionId,
  () => {
    void refreshTokenStats()
  },
)

function onScroll() {
  const el = scroller.value
  if (!el) return
  stickToBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60
}

function jumpBash(toolId?: string) {
  if (toolId) commandOut.value?.showTool(toolId)
}

const projectName = () => app.state?.workspace.split('/').filter(Boolean).pop() ?? '项目'
</script>

<template>
  <div class="h-full flex flex-col min-h-0 min-w-0 overflow-hidden border-l border-line">
    <div class="h-9 shrink-0 flex items-center gap-2 px-3 bg-surface border-b border-line">
      <span class="text-[11px] font-semibold tracking-wide text-muted uppercase">Agent</span>
      <span class="flex-1" />
      <button
        v-if="needsModelSetup(app.model)"
        class="text-[11px] text-accent hover:underline"
        @click="showModelGuide"
      >配置模型</button>
    </div>
    <main class="flex-1 flex flex-col min-h-0 min-w-0 overflow-hidden bg-bg">
      <div ref="scroller" class="flex-1 min-w-0 overflow-y-auto overflow-x-hidden pt-4 pb-3" @scroll="onScroll">
        <div v-if="app.items.length === 0" class="h-full grid place-items-center text-center px-4">
          <div>
            <div class="mx-auto mb-3 w-fit">
              <MateBot badge />
            </div>
            <p class="text-ink-strong text-sm font-medium">CodingMate</p>
            <p class="text-muted text-xs mt-1.5 max-w-sm">
              {{ needsModelSetup(app.model)
                ? '还没有配置模型。先填好 API Key，再开始对话。'
                : app.sessions.length === 0
                  ? '当前项目还没有会话。点左侧「会话」里的「+ 新会话」，或直接输入开始。'
                  : '描述要写的代码，Agent 会在当前项目作用域内读改文件、跑命令与测试' }}
            </p>
            <button
              v-if="needsModelSetup(app.model)"
              class="mt-3 h-8 px-3 rounded-md bg-accent text-white text-xs"
              @click="showModelGuide"
            >去配置模型</button>
            <p v-else class="text-faint text-[11px] mt-3 font-mono">Enter 发送 · Shift+Enter 换行 · / 命令 · @ 文件</p>
          </div>
        </div>

        <template v-for="(item, idx) in app.items" :key="item.key">
          <div v-if="item.kind === 'user'" class="flex flex-row-reverse gap-3 px-4 mb-5">
            <div class="flex flex-col items-end max-w-[520px]">
              <div class="rounded-[14px] rounded-tr-[4px] px-4 py-2.5 bg-accent/[0.09] border border-accent/20 text-ink-strong text-[13.5px] leading-relaxed whitespace-pre-wrap">
                {{ item.text }}
              </div>
            </div>
          </div>

          <div v-else class="px-4" :class="idx === 0 || app.items[idx - 1]?.kind === 'user' ? 'mb-2' : 'mb-1.5'">
            <div
              v-if="idx === 0 || app.items[idx - 1]?.kind === 'user'"
              class="flex items-center gap-2.5 mb-2.5"
            >
              <MateBot badge />
              <span class="text-[11px] text-faint font-medium">CodingMate · {{ projectName() }}</span>
            </div>
            <div class="max-w-[720px]">
              <div v-if="item.kind === 'text'" class="text-[14.5px] leading-relaxed text-ink tracking-tight mb-3 max-w-[600px]">
                <MarkdownText :source="item.text ?? ''" />
              </div>
              <details v-else-if="item.kind === 'thinking'" class="group mb-2 max-w-[600px]">
                <summary class="cursor-pointer list-none flex items-center gap-1.5 text-[11px] text-faint hover:text-muted">
                  <span class="text-[10px] group-open:rotate-90 transition-transform">▸</span>
                  思考过程
                </summary>
                <p class="mt-1.5 text-muted text-[12px] leading-relaxed border-l-2 border-line pl-3 py-0.5 whitespace-pre-wrap">{{ item.text }}</p>
              </details>
              <p v-else-if="item.kind === 'notice'" class="text-faint text-[11px] font-mono mb-1">· {{ item.text }}</p>
              <div v-else-if="item.kind === 'error'" class="text-danger text-xs bg-danger/10 border border-danger/30 rounded-lg px-3 py-2 mb-2 max-w-[600px]">
                {{ item.text }}
              </div>

              <ToolCard v-else-if="item.kind === 'tool'" :item="item" @jump="jumpBash" />
              <ApprovalCard v-else-if="item.kind === 'approval'" :item="item" />
            </div>
          </div>
        </template>
      </div>

      <div
        v-if="app.pendingApprovalId"
        class="mx-4 mb-1.5 h-8 rounded-lg border border-accent/20 bg-accent/[0.05] flex items-center gap-2 px-3 text-[12px] text-muted"
      >
        <span class="w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />
        等待你确认上方操作后继续
      </div>

      <div class="px-4 pb-3">
        <div
          class="rounded-xl border bg-surface px-3.5 py-3 shadow-sm"
          :class="app.running ? 'border-line' : 'border-line-strong focus-within:border-accent/50'"
        >
          <textarea
            v-model="draft"
            rows="2"
            class="w-full bg-transparent outline-none resize-none text-[13.5px] text-ink placeholder:text-faint"
            :placeholder="needsModelSetup(app.model)
              ? '先配置模型后再发送…'
              : app.running ? 'Agent 运行中，可随时中断…' : `在 ${projectName()} 里继续写代码…`"
            @keydown="onKeydown"
          />
          <div class="flex items-center gap-2 mt-1.5 min-w-0">
            <span class="font-mono text-[10.5px] text-faint truncate" title="当前上下文估算（字符÷4）">
              上下文 {{ app.contextTokens == null ? '—' : app.contextTokens.toLocaleString() }}
            </span>
            <span class="font-mono text-[10.5px] text-faint truncate" title="会话累计输入 / 输出">
              {{ app.inputTokens.toLocaleString() }}/{{ app.outputTokens.toLocaleString() }}
            </span>
            <button
              class="font-mono text-[10.5px] text-faint hover:text-accent disabled:opacity-40 shrink-0"
              :disabled="app.running || compacting"
              title="压缩上下文以节省 token"
              @click="compact"
            >{{ compacting ? '压缩中…' : '压缩' }}</button>
            <span
              v-if="compactMsg"
              class="font-mono text-[10.5px] truncate"
              :class="compactMsg.includes('失败') ? 'text-danger' : 'text-ok'"
            >{{ compactMsg }}</span>
            <span class="flex-1" />
            <button
              v-if="app.running"
              class="h-8 px-3.5 rounded-lg border border-danger/50 bg-danger/10 text-danger text-[12px] font-medium"
              @click="stopTurn"
            >中断</button>
            <button
              v-else
              class="w-8 h-8 rounded-lg bg-accent text-white grid place-items-center text-sm font-bold disabled:opacity-40"
              :disabled="!draft.trim()"
              @click="submit"
            >↑</button>
          </div>
        </div>
      </div>
    </main>

    <CommandOutput ref="commandOut" />
  </div>
</template>
