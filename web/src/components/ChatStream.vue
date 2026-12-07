<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import { app, sendMessage, stopTurn } from '../stores/app'
import { api, ApiError } from '../lib/api'
import ToolCard from './ToolCard.vue'
import ApprovalCard from './ApprovalCard.vue'
import MarkdownText from './MarkdownText.vue'

const draft = ref('')
const scroller = ref<HTMLElement | null>(null)
const sessionTokens = ref<number | null>(null)
const compacting = ref(false)
const compactMsg = ref('')

async function submit() {
  const text = draft.value
  if (!text.trim() || app.running) return
  draft.value = ''
  await sendMessage(text)
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}

async function refreshTokens() {
  try {
    sessionTokens.value = (await api.sessionTokens()).tokens
  } catch {
    /* 估算失败不阻塞界面 */
  }
}

async function compact() {
  compacting.value = true
  compactMsg.value = ''
  try {
    const r = await api.compactSession()
    compactMsg.value = `已压缩：${r.before_tokens} → ${r.after_tokens} tokens`
    sessionTokens.value = r.after_tokens
  } catch (err) {
    compactMsg.value = err instanceof ApiError ? err.message : '压缩失败'
  } finally {
    compacting.value = false
    setTimeout(() => (compactMsg.value = ''), 4000)
  }
}

// 新条目或流式文本到达时贴底滚动；用户上翻查看历史时不强行拉回。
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
  () => refreshTokens(),
)
onMounted(refreshTokens)
function onScroll() {
  const el = scroller.value
  if (!el) return
  stickToBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60
}
</script>

<template>
  <main class="flex-1 flex flex-col min-h-0 bg-bg">
    <div ref="scroller" class="flex-1 overflow-y-auto pt-6 pb-3" @scroll="onScroll">
      <div v-if="app.items.length === 0" class="h-full grid place-items-center text-center px-6">
        <div>
          <div class="w-12 h-12 rounded-xl bg-accent/15 border border-accent/35 text-accent grid place-items-center font-mono text-lg mx-auto mb-3">AI</div>
          <p class="text-ink-strong text-sm font-medium">基础设施 Copilot</p>
          <p class="text-muted text-xs mt-1.5 max-w-sm">描述你的任务，Agent 会在权限管控下读改代码并排查数据库、缓存、容器与远程主机</p>
          <p class="text-faint text-[11px] mt-3 font-mono">/ 斜杠命令 · @ 引用文件 · Enter 发送 · Shift+Enter 换行</p>
        </div>
      </div>

      <template v-for="item in app.items" :key="item.key">
        <!-- 用户：右侧 -->
        <div v-if="item.kind === 'user'" class="flex flex-row-reverse gap-3 px-7 mb-5">
          <div class="w-[30px] h-[30px] rounded-lg shrink-0 grid place-items-center text-[13px] font-semibold bg-surface-3 border border-line-strong text-ink">我</div>
          <div class="flex flex-col items-end max-w-[560px]">
            <div class="text-[11.5px] text-faint font-mono mb-1.5">你</div>
            <div class="rounded-[10px] rounded-tr-[3px] px-3.5 py-2.5 bg-accent/[0.14] border border-accent/30 text-ink-strong">
              <span class="font-mono text-[12.5px] whitespace-pre-wrap">{{ item.text }}</span>
            </div>
          </div>
        </div>

        <!-- AI：左侧，头像 + 列 -->
        <div v-else class="flex gap-3 px-7 mb-5">
          <div class="w-[30px] h-[30px] rounded-lg shrink-0 grid place-items-center text-[13px] font-semibold font-mono bg-accent/15 border border-accent/35 text-accent">AI</div>
          <div class="flex flex-col min-w-0 max-w-[780px] flex-1">
            <div class="text-[11.5px] text-faint font-mono mb-1.5">基础设施 Copilot</div>

            <div v-if="item.kind === 'text'" class="rounded-[10px] rounded-tl-[3px] px-4 py-3 bg-surface border border-line">
              <MarkdownText :source="item.text ?? ''" />
            </div>
            <p v-else-if="item.kind === 'thinking'" class="text-muted text-xs italic border-l-2 border-line pl-3 py-0.5 max-w-[760px]">
              {{ item.text }}
            </p>
            <p v-else-if="item.kind === 'notice'" class="text-faint text-xs font-mono max-w-[760px]">· {{ item.text }}</p>
            <div v-else-if="item.kind === 'error'" class="text-danger text-xs max-w-[760px] bg-red-500/10 border border-danger/30 rounded-lg px-3 py-2">
              {{ item.text }}
            </div>

            <ToolCard v-else-if="item.kind === 'tool'" :item="item" />
            <ApprovalCard v-else-if="item.kind === 'approval'" :item="item" />
          </div>
        </div>
      </template>
    </div>

    <!-- 审批吸顶提示 -->
    <div v-if="app.pendingApprovalId" class="mx-7 mb-1.5 h-8 rounded-[5px] bg-warn/10 border border-warn/40 flex items-center px-3 text-warn font-mono text-[11.5px]">
      ⏸ 有一个写操作等待审批，引擎已暂停 · 10 分钟无操作将自动拒绝
    </div>

    <div class="px-7 pb-3.5">
      <div class="rounded-xl border bg-surface px-3.5 py-3" :class="app.running ? 'border-line' : 'border-line-strong focus-within:border-accent/55 focus-within:shadow-[0_0_0_2px_rgba(94,200,248,.1)]'">
        <textarea
          v-model="draft"
          rows="2"
          class="w-full bg-transparent outline-none resize-none text-[13px] text-ink placeholder:text-faint"
          :placeholder="app.running ? 'Agent 运行中，可随时中断…' : '输入任务，Enter 发送 / Shift+Enter 换行'"
          @keydown="onKeydown"
        />
        <div class="flex items-center gap-2.5 mt-1.5">
          <span class="font-mono text-[10.5px] text-faint"><b class="text-muted font-medium">/</b> 命令</span>
          <span class="font-mono text-[10.5px] text-faint"><b class="text-muted font-medium">@</b> 文件</span>
          <template v-if="sessionTokens !== null">
            <span class="font-mono text-[10.5px] text-faint">上下文 <b class="text-muted font-medium">{{ sessionTokens.toLocaleString() }}</b> tokens</span>
            <button
              class="font-mono text-[10.5px] text-faint hover:text-accent disabled:opacity-40"
              :disabled="app.running || compacting"
              title="裁剪旧工具输出并在超阈值时生成摘要，节省 token"
              @click="compact"
            >{{ compacting ? '压缩中…' : '压缩' }}</button>
            <span v-if="compactMsg" class="font-mono text-[10.5px] text-ok">{{ compactMsg }}</span>
          </template>
          <span class="flex-1" />
          <button
            v-if="app.running"
            class="h-7 px-3.5 rounded-[5px] border border-danger/50 bg-red-500/10 text-danger font-mono text-[11.5px] inline-flex items-center gap-1.5 hover:bg-red-500/20"
            @click="stopTurn"
          >
            <span class="w-[9px] h-[9px] bg-danger rounded-[1.5px]" />中断任务
          </button>
          <button
            v-else
            class="h-7 px-4 rounded-[5px] bg-accent/15 border border-accent/40 text-accent font-mono text-[11.5px] hover:bg-accent/25 disabled:opacity-40"
            :disabled="!draft.trim()"
            @click="submit"
          >发送 ⏎</button>
        </div>
      </div>
    </div>
  </main>
</template>
