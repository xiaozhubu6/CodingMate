<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { app } from '../stores/app'
import { openSettings } from '../stores/settings'
import { openPalette } from '../stores/palette'
import { themeUi, toggleTheme } from '../stores/theme'
import { api, ApiError } from '../lib/api'
import MateBot from './MateBot.vue'

const projectName = computed(() => app.state?.workspace.split('/').filter(Boolean).pop() ?? '—')

const modes = [
  { value: 'read_only', label: 'Ask', desc: '只读，不写文件、不跑命令' },
  { value: 'workspace_write', label: 'Agent', desc: '本项目可写，写操作需确认' },
  { value: 'full_access', label: 'Auto', desc: '自动执行，跳过工具确认' },
] as const

const modeOpen = ref(false)
const modeError = ref('')
const mcpCount = ref(0)
const skillCount = ref(0)

const currentMode = computed(() => app.state?.permission_mode ?? 'workspace_write')
const currentLabel = computed(
  () => modes.find((m) => m.value === currentMode.value)?.label ?? '—',
)
const isAuto = computed(() => currentMode.value === 'full_access')

async function pickMode(value: string) {
  modeError.value = ''
  modeOpen.value = false
  if (value === currentMode.value) return
  try {
    await api.setPermissionMode(value)
    if (app.state) app.state.permission_mode = value
  } catch (err) {
    modeError.value = err instanceof ApiError ? err.message : '切换失败'
  }
}

function onDocClick(e: MouseEvent) {
  const el = e.target as HTMLElement | null
  if (!el?.closest('[data-mode-menu]')) modeOpen.value = false
}

onMounted(async () => {
  document.addEventListener('click', onDocClick)
  try {
    const [mcp, skills] = await Promise.all([api.mcpList(), api.skillsList()])
    mcpCount.value = mcp.servers?.length ?? 0
    skillCount.value = skills.skills?.length ?? 0
  } catch {
    /* 顶栏计数失败不阻塞 */
  }
})

onUnmounted(() => document.removeEventListener('click', onDocClick))
</script>

<template>
  <header class="h-12 shrink-0 flex items-center gap-3 px-4 bg-surface border-b border-line text-xs">
    <div class="flex items-center gap-2 font-semibold text-[13.5px] text-ink-strong tracking-tight">
      <MateBot size="sm" />
      <span>CodingMate</span>
    </div>
    <span class="inline-flex items-center gap-1.5 h-[26px] px-2.5 rounded-md border border-line bg-surface-2 text-muted">
      <b class="text-ink font-medium">{{ projectName }}</b>
      <span class="text-faint">· main</span>
    </span>

    <div class="relative" data-mode-menu>
      <button
        class="inline-flex items-center gap-1.5 h-[26px] px-2.5 rounded-md border font-medium"
        :class="isAuto
          ? 'border-accent/40 bg-accent/10 text-accent'
          : 'border-line bg-surface-2 text-muted hover:text-ink'"
        title="切换运行模式"
        @click.stop="modeOpen = !modeOpen"
      >
        <span
          class="w-1.5 h-1.5 rounded-full"
          :class="isAuto ? 'bg-accent' : currentMode === 'read_only' ? 'bg-faint' : 'bg-ok'"
        />
        {{ currentLabel }}
        <span class="text-faint font-normal">▾</span>
      </button>
      <div
        v-if="modeOpen"
        class="absolute left-0 top-8 z-30 w-[220px] rounded-lg border border-line bg-surface shadow-lg py-1"
      >
        <button
          v-for="m in modes"
          :key="m.value"
          class="w-full px-3 py-2 text-left hover:bg-surface-2"
          :class="currentMode === m.value ? 'bg-accent/[0.06]' : ''"
          @click="pickMode(m.value)"
        >
          <div class="flex items-center gap-2">
            <span class="text-[12.5px] font-medium text-ink-strong">{{ m.label }}</span>
            <span
              v-if="currentMode === m.value"
              class="text-[10px] text-accent"
            >当前</span>
          </div>
          <p class="text-[11px] text-muted mt-0.5 leading-snug">{{ m.desc }}</p>
        </button>
      </div>
      <p v-if="modeError" class="absolute left-0 top-8 z-30 text-[11px] text-danger whitespace-nowrap">{{ modeError }}</p>
    </div>

    <span class="inline-flex items-center gap-1.5 h-[26px] px-2.5 rounded-md border border-line bg-surface-2 text-muted">
      {{ app.model?.resolved_model ?? '—' }}
    </span>

    <button
      class="pill-button hidden md:inline-flex max-w-[230px]"
      :title="`模型：${app.model?.resolved_model ?? '—'}（点击设置）`"
      @click="openSettings('models')"
    >
      <Icon name="cpu" :size="12" class="text-faint" />
      <span class="text-faint hidden xl:inline">model</span>
      <b class="min-w-0 truncate text-ink font-medium">{{ app.model?.resolved_model ?? '—' }}</b>
    </button>

    <button
      class="pill-button hidden lg:inline-flex"
      title="权限模式（点击设置）"
      @click="openSettings('permissions')"
    >
      <Icon name="shield" :size="12" class="text-faint" />
      <span class="text-faint hidden xl:inline">perm</span>
      <b class="text-ink font-medium">{{ permLabel[app.state?.permission_mode ?? ''] ?? '—' }}</b>
    </button>

    <span class="flex-1" />
    <span class="inline-flex items-center gap-1.5 h-[26px] px-2.5 rounded-md border border-line bg-surface-2 text-muted">
      <i class="w-1.5 h-1.5 rounded-full bg-ok" />
      MCP {{ mcpCount }}
    </span>
    <span class="inline-flex items-center gap-1.5 h-[26px] px-2.5 rounded-md border border-line bg-surface-2 text-muted">
      Skills {{ skillCount }}
    </span>

    <button
      class="h-[26px] min-w-[26px] px-1.5 rounded-md text-muted hover:text-ink hover:bg-surface-2 border border-transparent hover:border-line font-mono text-[11px]"
      title="命令面板（⌘K）"
      aria-label="打开命令面板"
      @click="openPalette()"
    >
      <Icon name="search" :size="15" class="sm:hidden" />
      <span class="hidden sm:inline text-[11px] text-muted">⌘K</span>
    </button>

    <button
      class="w-[26px] h-[26px] rounded-md text-muted hover:text-ink hover:bg-surface-2 border border-transparent hover:border-line"
      :title="themeUi.theme === 'dark' ? '切换到亮色' : '切换到深色'"
      @click="toggleTheme"
    >{{ themeUi.theme === 'dark' ? '☾' : '☀' }}</button>
    <button
      class="w-[26px] h-[26px] rounded-md text-muted hover:text-ink hover:bg-surface-2 border border-transparent hover:border-line"
      title="设置（⌘,）"
      @click="openSettings()"
    >⚙</button>
  </header>
</template>
