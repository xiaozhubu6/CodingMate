<script setup lang="ts">
import { computed } from 'vue'
import { closeSettings, settingsUi, type SettingsTab } from '../stores/settings'
import ModelProfilesPanel from './ModelProfilesPanel.vue'
import ModelPanel from './ModelPanel.vue'
import ConnectionsPanel from './ConnectionsPanel.vue'
import McpPanel from './McpPanel.vue'
import SkillsPanel from './SkillsPanel.vue'
import PermissionsPanel from './PermissionsPanel.vue'
import Icon from './Icon.vue'

const tabs: { id: SettingsTab; label: string; icon: string }[] = [
  { id: 'models', label: '模型档案', icon: 'layers' },
  { id: 'model', label: '当前模型参数', icon: 'sliders' },
  { id: 'connections', label: '运维连接', icon: 'database' },
  { id: 'mcp', label: 'MCP 服务', icon: 'plug' },
  { id: 'skills', label: '技能', icon: 'sparkles' },
  { id: 'permissions', label: '权限与沙箱', icon: 'shield' },
  { id: 'about', label: '关于', icon: 'info' },
]
const active = computed(() => settingsUi.tab)
const activeLabel = computed(() => tabs.find((t) => t.id === active.value)?.label ?? '设置')
</script>

<template>
  <div
    v-if="settingsUi.open"
    class="fixed inset-0 z-[60] bg-black/60 backdrop-blur-[2px] grid place-items-center p-3 sm:p-6"
    @click.self="closeSettings"
  >
    <div
      class="pop-in w-full max-w-[920px] h-[calc(100dvh-24px)] sm:h-[660px] max-h-[680px] bg-surface border border-line-strong rounded-xl overflow-hidden grid grid-rows-[auto_1fr] sm:grid-rows-1 sm:grid-cols-[184px_1fr] shadow-2xl"
      role="dialog"
      aria-modal="true"
      aria-label="设置"
    >
      <nav class="border-b sm:border-b-0 sm:border-r border-line p-2.5 sm:p-3 bg-surface-2/70 flex sm:flex-col gap-1 overflow-x-auto sm:overflow-y-auto">
        <button
          v-for="t in tabs"
          :key="t.id"
          class="h-9 px-3 rounded-lg flex items-center gap-2.5 text-[12.5px] whitespace-nowrap sm:w-full shrink-0 border text-left transition-colors"
          :class="active === t.id
            ? 'bg-surface-3 text-ink-strong border-line-strong shadow-sm'
            : 'text-muted border-transparent hover:text-ink hover:bg-surface-2'"
          @click="settingsUi.tab = t.id"
        >
          <Icon :name="t.icon" :size="15" class="shrink-0" />
          {{ t.label }}
        </button>
      </nav>

      <section class="p-4 sm:p-5 overflow-y-auto min-w-0">
        <div class="flex items-center gap-3 mb-4">
          <h2 class="flex-1 text-[14px] font-semibold text-ink-strong">{{ activeLabel }}</h2>
          <button class="icon-button !h-7 !w-7" aria-label="关闭设置" @click="closeSettings">
            <Icon name="x" :size="15" />
          </button>
        </div>

        <ModelProfilesPanel v-if="active === 'models'" />
        <ModelPanel v-else-if="active === 'model'" />
        <ConnectionsPanel v-else-if="active === 'connections'" />
        <McpPanel v-else-if="active === 'mcp'" />
        <SkillsPanel v-else-if="active === 'skills'" />
        <PermissionsPanel v-else-if="active === 'permissions'" />
        <div v-else class="text-muted text-xs leading-6">
          <p class="text-ink text-[13px] font-semibold mb-2">基础设施 Copilot · v0.1</p>
          <p>本地桌面 Coding Agent：编码与基础设施排查一体，所有数据保存在本机。</p>
          <p class="mt-2">服务只绑定 127.0.0.1，启动令牌仅存在于内存；配置目录 ~/.codingagent/。</p>
          <p class="mt-2 font-mono text-faint">FastAPI + SSE · Vue 3 · pywebview</p>
        </div>
      </section>
    </div>
  </div>
</template>
