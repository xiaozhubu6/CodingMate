<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  app,
  clearAllSessions,
  forkCurrent,
  newSession,
  pickAndSwitchWorkspace,
  refreshTokenStats,
  reloadCurrentSession,
  selectSession,
} from '../stores/app'
import { closePalette, paletteUi } from '../stores/palette'
import { openSettings } from '../stores/settings'
import { toggleTheme } from '../stores/theme'
import { filterCommands, groupOrder } from '../lib/commands'
import { api } from '../lib/api'
import Icon from './Icon.vue'

interface Command {
  id: string
  group: string
  label: string
  hint?: string
  keywords: string
  run: () => unknown | Promise<unknown>
  disabled?: () => boolean
}

const inputEl = ref<HTMLInputElement | null>(null)
const activeIndex = ref(0)

// 静态命令：每个都对应真实可执行动作，不放假入口。
const staticCommands = computed<Command[]>(() => [
  {
    id: 'new-session', group: '会话', label: '新建会话', keywords: 'new session 新建 会话',
    run: () => newSession(),
  },
  {
    id: 'fork', group: '会话', label: 'fork 当前会话', hint: '运行中禁用',
    keywords: 'fork 分支 时间旅行', disabled: () => app.running,
    run: () => forkCurrent(),
  },
  {
    id: 'clear', group: '会话', label: '删除当前工作区全部会话',
    keywords: 'clear 清空 删除 历史', disabled: () => app.running,
    run: async () => {
      if (window.confirm('确定删除当前工作区的全部历史会话？此操作不可恢复。')) await clearAllSessions()
    },
  },
  {
    id: 'workspace', group: '会话', label: '切换工作区（可视化选择文件夹）',
    keywords: 'workspace 工作区 切换 文件夹', disabled: () => app.running,
    run: () => pickAndSwitchWorkspace(),
  },
  {
    id: 'compact', group: 'Agent', label: '压缩当前上下文以节省 token',
    keywords: 'compact 压缩 token 上下文', disabled: () => app.running,
    run: async () => {
      await api.compactSession()
      await reloadCurrentSession()
      await refreshTokenStats()
    },
  },
  {
    id: 'stop', group: 'Agent', label: '中断当前任务',
    keywords: 'stop 中断 停止 cancel', disabled: () => !app.running,
    run: () => api.stop(),
  },
  {
    id: 'tab-models', group: '设置', label: '打开模型档案', keywords: 'model models 模型 档案 profile',
    run: () => openSettings('models'),
  },
  {
    id: 'tab-connections', group: '设置', label: '打开运维连接', keywords: 'connection connections 运维 连接 数据库 redis',
    run: () => openSettings('connections'),
  },
  {
    id: 'tab-mcp', group: '设置', label: '打开 MCP 服务', keywords: 'mcp mcp server 服务器',
    run: () => openSettings('mcp'),
  },
  {
    id: 'tab-skills', group: '设置', label: '打开技能管理', keywords: 'skill skills 技能 插件',
    run: () => openSettings('skills'),
  },
  {
    id: 'tab-permissions', group: '设置', label: '打开权限与沙箱', keywords: 'permission permissions 权限 沙箱 sandbox 审批',
    run: () => openSettings('permissions'),
  },
  {
    id: 'theme', group: '界面', label: '切换深 / 亮色主题', keywords: 'theme 主题 深色 亮色 dark light',
    run: () => toggleTheme(),
  },
])

// 动态会话命令：标题可搜索，回车即切换。
const sessionCommands = computed<Command[]>(() =>
  app.sessions.slice(0, 8).map((s) => ({
    id: `session-${s.id}`,
    group: '切换会话',
    label: s.title || '未命名会话',
    hint: s.id.slice(0, 8),
    keywords: `${s.title} ${s.id} session sessions 会话 切换`,
    disabled: () => app.running || s.id === app.currentSessionId,
    run: () => selectSession(s.id),
  })),
)

const allCommands = computed(() => [...staticCommands.value, ...sessionCommands.value])

const filtered = computed(() => filterCommands(allCommands.value, paletteUi.query))

// 过滤结果变化时把高亮重置到第一个可用项。
watch(filtered, () => {
  activeIndex.value = filtered.value.findIndex((c) => !c.disabled?.())
  if (activeIndex.value < 0) activeIndex.value = 0
})

watch(
  () => paletteUi.open,
  async (open) => {
    if (open) {
      activeIndex.value = 0
      await nextTick()
      inputEl.value?.focus()
    }
  },
)

function move(delta: number) {
  const list = filtered.value
  if (!list.length) return
  let next = activeIndex.value
  for (let i = 0; i < list.length; i++) {
    next = (next + delta + list.length) % list.length
    if (!list[next].disabled?.()) {
      activeIndex.value = next
      return
    }
  }
}

async function execute(cmd?: Command) {
  const target = cmd ?? filtered.value[activeIndex.value]
  if (!target || target.disabled?.()) return
  closePalette()
  try {
    await target.run()
  } catch {
    /* 错误由全局 globalError 或具体面板承接 */
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    move(1)
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    move(-1)
  } else if (e.key === 'Enter') {
    e.preventDefault()
    execute()
  } else if (e.key === 'Escape') {
    e.preventDefault()
    closePalette()
  }
}

// 分组标题渲染顺序
const groupOrderComputed = computed(() => groupOrder(filtered.value))
function commandsInGroup(group: string) {
  return filtered.value.map((c, i) => ({ c, i })).filter((x) => x.c.group === group)
}
</script>

<template>
  <div v-if="paletteUi.open" class="fixed inset-0 z-[70] bg-black/55 backdrop-blur-[2px] p-3 sm:p-6" @click.self="closePalette">
    <div class="pop-in absolute top-[10%] sm:top-[12%] left-1/2 -translate-x-1/2 w-[calc(100%-24px)] sm:w-[680px] max-h-[72%] flex flex-col bg-surface border border-line-strong rounded-xl overflow-hidden shadow-2xl">
      <div class="flex items-center gap-2.5 px-4 py-3.5 border-b border-line">
        <span class="text-accent"><Icon name="command" :size="17" /></span>
        <input
          ref="inputEl"
          v-model="paletteUi.query"
          class="flex-1 min-w-0 bg-transparent border-none outline-none text-[14px] font-mono text-ink-strong placeholder:text-faint"
          placeholder="搜索命令或会话…"
          @keydown="onKeydown"
        />
        <kbd class="hidden sm:inline font-mono text-[10px] text-faint border border-line-strong rounded px-1.5 py-0.5">ESC</kbd>
        <button class="icon-button !h-7 !w-7 sm:hidden" aria-label="关闭命令面板" @click="closePalette">
          <Icon name="x" :size="15" />
        </button>
      </div>

      <div class="overflow-y-auto py-2">
        <div v-if="filtered.length === 0" class="py-10 text-center text-faint text-xs font-mono">没有匹配的命令</div>

        <template v-for="group in groupOrderComputed" :key="group">
          <div class="font-mono text-[10px] text-faint tracking-widest px-4 pt-2.5 pb-1">{{ group }}</div>
          <button
            v-for="{ c, i } in commandsInGroup(group)"
            :key="c.id"
            class="w-full h-10 px-4 flex items-center gap-3 text-left transition-colors"
            :class="[
              i === activeIndex ? 'bg-surface-3' : '',
              c.disabled?.() ? 'opacity-40 cursor-not-allowed' : 'hover:bg-surface-2',
            ]"
            @mouseenter="activeIndex = i"
            @click="execute(c)"
          >
            <span class="flex-1 min-w-0 text-[12.5px] text-ink truncate">{{ c.label }}</span>
            <span v-if="c.hint" class="font-mono text-[10.5px] text-faint shrink-0">{{ c.hint }}</span>
            <span v-if="c.disabled?.()" class="font-mono text-[10px] text-faint shrink-0">不可用</span>
          </button>
        </template>
      </div>

      <div class="border-t border-line px-4 py-2 flex gap-4 font-mono text-[10px] text-faint">
        <span>↑↓ 选择</span><span>↵ 执行</span><span>esc 关闭</span>
      </div>
    </div>
  </div>
</template>
