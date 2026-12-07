<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { app, sendMessage, stopTurn } from '../stores/app'
import ToolCard from './ToolCard.vue'
import ApprovalCard from './ApprovalCard.vue'
import MarkdownText from './MarkdownText.vue'

const draft = ref('')
const scroller = ref<HTMLElement | null>(null)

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
function onScroll() {
  const el = scroller.value
  if (!el) return
  stickToBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60
}
</script>

<template>
  <main class="flex-1 flex flex-col min-h-0 bg-bg">
    <div ref="scroller" class="flex-1 overflow-y-auto px-[34px] pt-4 pb-3" @scroll="onScroll">
      <div v-if="app.items.length === 0" class="h-full grid place-items-center text-center">
        <div>
          <div class="font-mono text-accent text-lg mb-2">&gt;_</div>
          <p class="text-muted text-sm">描述你的任务，Agent 会在权限管控下读改代码并排查基础设施</p>
          <p class="text-faint text-xs mt-2 font-mono">/ 斜杠命令 · @ 引用文件 · Enter 发送 · Shift+Enter 换行</p>
        </div>
      </div>

      <template v-for="item in app.items" :key="item.key">
        <div v-if="item.kind === 'user'" class="mb-3.5">
          <div class="font-mono text-[10.5px] text-faint mb-1 ml-0.5">你</div>
          <div class="font-mono text-[13px] text-ink-strong bg-surface border border-line border-l-2 border-l-accent rounded-[5px] px-3.5 py-2.5">
            <span class="text-accent mr-2">&gt;</span>{{ item.text }}
          </div>
        </div>

        <MarkdownText v-else-if="item.kind === 'text'" :source="item.text ?? ''" class="max-w-[760px] mb-2" />
        <p v-else-if="item.kind === 'thinking'" class="text-muted text-xs italic max-w-[760px] mb-2 border-l-2 border-line pl-3 py-0.5">
          {{ item.text }}
        </p>
        <p v-else-if="item.kind === 'notice'" class="text-faint text-xs font-mono max-w-[760px] mb-2">· {{ item.text }}</p>
        <p v-else-if="item.kind === 'error'" class="text-danger text-xs max-w-[760px] mb-2 bg-red-500/10 border border-danger/30 rounded px-3 py-2">
          {{ item.text }}
        </p>

        <ToolCard v-else-if="item.kind === 'tool'" :item="item" />
        <ApprovalCard v-else-if="item.kind === 'approval'" :item="item" />
      </template>
    </div>

    <!-- 审批吸顶提示：卡片滚出视口时仍能感知引擎在等待（评审问题 #2） -->
    <div v-if="app.pendingApprovalId" class="mx-[34px] mb-1.5 h-8 rounded-[5px] bg-warn/10 border border-warn/40 flex items-center px-3 text-warn font-mono text-[11.5px]">
      ⏸ 有一个写操作等待审批，引擎已暂停 · 10 分钟无操作将自动拒绝
    </div>

    <div class="px-[34px] pb-3.5">
      <div class="rounded-lg border bg-surface px-3.5 py-2.5" :class="app.running ? 'border-line' : 'border-line-strong focus-within:border-accent/55 focus-within:shadow-[0_0_0_2px_rgba(94,200,248,.1)]'">
        <textarea
          v-model="draft"
          rows="2"
          class="w-full bg-transparent outline-none resize-none font-mono text-[12.5px] text-ink placeholder:text-faint"
          :placeholder="app.running ? 'Agent 运行中，可随时中断…' : '输入任务，Enter 发送 / Shift+Enter 换行'"
          @keydown="onKeydown"
        />
        <div class="flex items-center gap-2.5 mt-1">
          <span class="font-mono text-[10.5px] text-faint"><b class="text-muted font-medium">/</b> 命令</span>
          <span class="font-mono text-[10.5px] text-faint"><b class="text-muted font-medium">@</b> 文件</span>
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
