<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { app, sendMessage, stopTurn } from '../stores/app'
import { api, ApiError } from '../lib/api'
import ToolCard from './ToolCard.vue'
import ApprovalCard from './ApprovalCard.vue'
import MarkdownText from './MarkdownText.vue'
import Icon from './Icon.vue'

const draft = ref('')
const scroller = ref<HTMLElement | null>(null)
const textareaEl = ref<HTMLTextAreaElement | null>(null)
const sessionTokens = ref<number | null>(null)
const compacting = ref(false)
const compactMsg = ref('')
const showJump = ref(false)

const canSend = computed(() => !!draft.value.trim() && !app.running)

const suggestions = [
  { title: '理解代码库', desc: '梳理目录结构、核心模块与调用链', prompt: '帮我梳理当前项目的目录结构和核心调用链，并说明各模块的职责。', icon: 'code' },
  { title: '检查最近改动', desc: '审查代码差异，找出潜在风险', prompt: '检查我最近的代码改动，指出潜在 bug、安全风险和需要补充的测试。', icon: 'git' },
  { title: '运行并修复测试', desc: '执行测试，定位失败原因', prompt: '运行项目测试；如果有失败用例，帮我定位原因并修复。', icon: 'check-circle' },
  { title: '排查线上问题', desc: '结合日志、SQL 与连接定位故障', prompt: '帮我排查一个接口响应变慢的问题，先给出排查步骤和需要查看的指标。', icon: 'activity' },
]

async function submit() {
  const text = draft.value
  if (!text.trim() || app.running) return
  draft.value = ''
  resetTextareaHeight()
  await sendMessage(text)
}

async function useSuggestion(text: string) {
  if (app.running) return
  draft.value = text
  await submit()
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}

function autoGrow() {
  const el = textareaEl.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 168)}px`
}

function resetTextareaHeight() {
  nextTick(() => {
    const el = textareaEl.value
    if (el) el.style.height = ''
  })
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
  () => app.items.map((i) => `${i.key}:${i.text?.length ?? 0}:${i.output?.length ?? 0}:${i.done ? 1 : 0}`).join('|'),
  async () => {
    await nextTick()
    const el = scroller.value
    if (el && stickToBottom) {
      el.scrollTop = el.scrollHeight
      showJump.value = false
    }
  },
)
watch(
  () => app.currentSessionId,
  async () => {
    stickToBottom = true
    showJump.value = false
    await refreshTokens()
    await nextTick()
    if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
  },
)
watch(draft, async () => {
  await nextTick()
  autoGrow()
})
onMounted(async () => {
  await refreshTokens()
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
})

function onScroll() {
  const el = scroller.value
  if (!el) return
  stickToBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 72
  showJump.value = !stickToBottom
}

function jumpToBottom() {
  const el = scroller.value
  if (!el) return
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  el.scrollTo({ top: el.scrollHeight, behavior: reduceMotion ? 'auto' : 'smooth' })
  stickToBottom = true
  showJump.value = false
}

// 同一轮里的工具卡、正文共用头像与名称，避免每张卡都重复一遍。
function showAgentMeta(index: number): boolean {
  return index === 0 || app.items[index - 1].kind === 'user'
}
</script>

<template>
  <main class="chat-surface relative flex-1 flex flex-col min-w-0 min-h-0">
    <div ref="scroller" class="flex-1 overflow-y-auto overscroll-contain" @scroll.passive="onScroll">
      <div
        class="mx-auto w-full max-w-[940px] px-4 sm:px-6 lg:px-8 pt-5 sm:pt-7 pb-6"
        :class="app.items.length === 0 ? 'h-full min-h-[430px]' : ''"
      >
        <div v-if="app.items.length === 0" class="h-full flex flex-col items-center justify-center text-center py-8">
          <div class="w-14 h-14 rounded-2xl bg-accent/10 border border-accent/30 text-accent grid place-items-center mb-5 shadow-[0_0_36px_rgba(94,200,248,.12)]">
            <Icon name="sparkles" :size="26" />
          </div>
          <h1 class="text-[22px] sm:text-[27px] leading-tight font-semibold tracking-tight text-ink-strong">
            今天想处理什么？
          </h1>
          <p class="text-muted text-[12.5px] sm:text-[13px] leading-6 mt-2.5 max-w-[540px]">
            描述任务，Agent 会在权限管控下读改代码，并排查数据库、缓存、容器与远程主机。
          </p>

          <div class="grid w-full max-w-[660px] grid-cols-1 sm:grid-cols-2 gap-2.5 mt-7">
            <button
              v-for="s in suggestions"
              :key="s.title"
              class="group text-left rounded-xl border border-line bg-surface/70 px-3.5 py-3 transition-all hover:bg-surface-2 hover:border-line-strong hover:-translate-y-px disabled:opacity-40 disabled:pointer-events-none"
              :disabled="app.running"
              @click="useSuggestion(s.prompt)"
            >
              <span class="flex items-center gap-2 text-[12.5px] font-medium text-ink-strong">
                <span class="text-faint group-hover:text-accent transition-colors">
                  <Icon :name="s.icon" :size="15" />
                </span>
                {{ s.title }}
              </span>
              <span class="block mt-1 pl-[23px] text-[11.5px] leading-5 text-faint">{{ s.desc }}</span>
            </button>
          </div>

          <p class="text-faint text-[10.5px] mt-6 font-mono hidden sm:block">
            Enter 发送 · Shift+Enter 换行 · 运行中可随时中断
          </p>
        </div>

        <template v-for="(item, index) in app.items" :key="item.key">
          <!-- 用户：右侧 -->
          <div v-if="item.kind === 'user'" class="message-in flex flex-row-reverse gap-2.5 sm:gap-3 mb-6">
            <div class="w-[30px] h-[30px] rounded-lg shrink-0 hidden sm:grid place-items-center text-[12px] font-semibold bg-surface-3 border border-line-strong text-ink">
              我
            </div>
            <div class="flex flex-col items-end max-w-[90%] sm:max-w-[78%]">
              <div class="text-[10.5px] text-faint font-mono mb-1.5">你</div>
              <div class="rounded-2xl rounded-tr-[4px] px-4 py-2.5 bg-accent/10 border border-accent/25 text-ink-strong">
                <span class="text-[13px] leading-6 whitespace-pre-wrap break-words">{{ item.text }}</span>
              </div>
            </div>
          </div>

          <!-- AI：左侧，头像 + 列；同一轮工具卡共享头像列 -->
          <div
            v-else
            class="message-in flex gap-2.5 sm:gap-3"
            :class="showAgentMeta(index) ? 'mb-6' : 'mb-2'"
          >
            <div
              v-if="showAgentMeta(index)"
              class="w-[30px] h-[30px] rounded-lg shrink-0 hidden sm:grid place-items-center font-mono bg-accent/10 border border-accent/30 text-accent"
            >
              <Icon name="sparkles" :size="15" />
            </div>
            <div v-else class="w-[30px] shrink-0 hidden sm:block" />

            <div class="flex flex-col min-w-0 max-w-full flex-1">
              <div v-if="showAgentMeta(index)" class="text-[10.5px] text-faint font-mono mb-1.5">
                基础设施 Copilot
              </div>

              <div v-if="item.kind === 'text'" class="rounded-xl rounded-tl-[4px] px-4 py-3.5 bg-surface border border-line">
                <MarkdownText :source="item.text ?? ''" />
              </div>
              <p v-else-if="item.kind === 'thinking'" class="text-muted text-xs italic border-l-2 border-line pl-3 py-0.5 max-w-[760px]">
                {{ item.text }}
              </p>
              <p v-else-if="item.kind === 'notice'" class="text-faint text-xs font-mono max-w-[760px]">· {{ item.text }}</p>
              <div v-else-if="item.kind === 'error'" class="text-danger text-xs max-w-[760px] bg-danger/10 border border-danger/30 rounded-lg px-3 py-2">
                {{ item.text }}
              </div>

              <ToolCard v-else-if="item.kind === 'tool'" :item="item" />
              <ApprovalCard v-else-if="item.kind === 'approval'" :item="item" />
            </div>
          </div>
        </template>
      </div>
    </div>

    <button
      v-if="showJump"
      class="absolute left-1/2 -translate-x-1/2 bottom-[142px] z-10 h-7 px-3 rounded-full border border-line-strong bg-surface/95 text-muted text-[11px] font-mono shadow-lg backdrop-blur hover:text-ink hover:border-accent/40 inline-flex items-center gap-1"
      @click="jumpToBottom"
    >
      <Icon name="chevron-down" :size="12" />回到底部
    </button>

    <div class="relative z-10 px-3 sm:px-6 lg:px-8 pb-3 sm:pb-4">
      <div class="mx-auto w-full max-w-[940px]">
        <!-- 审批吸顶提示 -->
        <div
          v-if="app.pendingApprovalId"
          class="mb-2 h-8 rounded-lg bg-warn/10 border border-warn/35 flex items-center px-3 text-warn font-mono text-[11px] sm:text-[11.5px]"
        >
          <Icon name="alert" :size="13" class="mr-1.5 shrink-0" />
          <span class="truncate">有一个写操作等待审批，引擎已暂停 · 10 分钟无操作将自动拒绝</span>
        </div>

        <div
          class="rounded-2xl border bg-surface px-3.5 sm:px-4 py-3 shadow-[0_10px_36px_rgba(0,0,0,.16)] transition-all"
          :class="app.running
            ? 'border-line-strong'
            : 'border-line-strong/80 focus-within:border-accent/55 focus-within:shadow-[0_0_0_3px_rgba(94,200,248,.08),0_10px_36px_rgba(0,0,0,.18)]'"
        >
          <textarea
            ref="textareaEl"
            v-model="draft"
            rows="2"
            class="w-full bg-transparent outline-none resize-none text-[13px] leading-6 text-ink placeholder:text-faint/90 max-h-[168px]"
            :placeholder="app.running ? 'Agent 正在执行，可中断后继续输入…' : '输入任务，Enter 发送 / Shift+Enter 换行'"
            @keydown="onKeydown"
            @input="autoGrow"
          />
          <div class="flex items-center gap-x-3 gap-y-2 mt-1.5 min-h-8">
            <span class="hidden md:inline font-mono text-[10.5px] text-faint whitespace-nowrap">
              Enter 发送 · Shift+Enter 换行
            </span>
            <template v-if="sessionTokens !== null">
              <span class="font-mono text-[10.5px] text-faint whitespace-nowrap">
                上下文 <b class="text-muted font-medium">{{ sessionTokens.toLocaleString() }}</b>
              </span>
              <button
                class="font-mono text-[10.5px] text-faint hover:text-accent disabled:opacity-40 transition-colors whitespace-nowrap"
                :disabled="app.running || compacting"
                title="裁剪旧工具输出并在超阈值时生成摘要，节省 token"
                @click="compact"
              >{{ compacting ? '压缩中…' : '压缩' }}</button>
              <span v-if="compactMsg" class="font-mono text-[10.5px] text-ok truncate">{{ compactMsg }}</span>
            </template>
            <span class="flex-1" />
            <button
              v-if="app.running"
              class="h-8 px-3.5 rounded-lg border border-danger/45 bg-danger/10 text-danger text-[12px] font-medium inline-flex items-center gap-1.5 hover:bg-danger/20 active:scale-[.98] transition-all whitespace-nowrap"
              @click="stopTurn"
            >
              <Icon name="stop" :size="12" />中断任务
            </button>
            <button
              v-else
              class="h-8 px-4 rounded-lg text-[12px] font-semibold inline-flex items-center gap-1.5 active:scale-[.98] transition-all whitespace-nowrap"
              :class="canSend
                ? 'bg-accent text-[#04121a] hover:brightness-110 shadow-[0_4px_16px_rgba(94,200,248,.18)]'
                : 'bg-surface-2 text-faint border border-line cursor-not-allowed'"
              :disabled="!canSend"
              @click="submit"
            >
              发送
              <Icon name="send" :size="13" />
            </button>
          </div>
        </div>
        <p class="hidden sm:block text-center text-[10px] text-faint/80 mt-2">
          写操作需经审批 · AI 生成内容请核对
        </p>
      </div>
    </div>
  </main>
</template>
