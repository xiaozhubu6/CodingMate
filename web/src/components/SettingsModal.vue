<script setup lang="ts">
import { computed } from 'vue'
import { closeSettings, settingsUi, type SettingsTab } from '../stores/settings'
import ModelProfilesPanel from './ModelProfilesPanel.vue'
import ModelPanel from './ModelPanel.vue'
import ConnectionsPanel from './ConnectionsPanel.vue'
import McpPanel from './McpPanel.vue'
import SkillsPanel from './SkillsPanel.vue'
import PermissionsPanel from './PermissionsPanel.vue'
import UsagePanel from './UsagePanel.vue'

const tabs: { id: SettingsTab; label: string; icon: string }[] = [
  { id: 'models', label: '模型档案', icon: '◈' },
  { id: 'model', label: '当前模型参数', icon: '⚙' },
  { id: 'usage', label: '用量统计', icon: 'Σ' },
  { id: 'connections', label: '运维连接', icon: '⛁' },
  { id: 'mcp', label: 'MCP 服务', icon: 'M' },
  { id: 'skills', label: '技能', icon: '✦' },
  { id: 'permissions', label: '权限与沙箱', icon: '🛡' },
]
const active = computed(() => settingsUi.tab)
</script>

<template>
  <div v-if="settingsUi.open" class="absolute inset-0 z-30 bg-black/60 grid place-items-center" @click.self="closeSettings">
    <div class="w-[920px] h-[660px] bg-surface border border-line-strong rounded-[10px] overflow-hidden grid grid-cols-[180px_1fr]">
      <nav class="border-r border-line p-3 bg-surface-2 overflow-y-auto">
        <div v-for="t in tabs" :key="t.id"
          class="h-[34px] px-3 rounded-[5px] flex items-center gap-2.5 text-[12.5px] cursor-pointer border mb-0.5"
          :class="active === t.id ? 'bg-surface-3 text-ink-strong border-line-strong' : 'text-muted border-transparent hover:text-ink'"
          @click="settingsUi.tab = t.id">
          <span class="font-mono w-4 text-center">{{ t.icon }}</span>{{ t.label }}
        </div>
      </nav>
      <section class="p-5 overflow-y-auto">
        <div class="text-sm font-semibold text-ink-strong mb-1">{{ tabs.find((t) => t.id === active)?.label }}</div>
        <ModelProfilesPanel v-if="active === 'models'" />
        <ModelPanel v-else-if="active === 'model'" />
        <UsagePanel v-else-if="active === 'usage'" />
        <ConnectionsPanel v-else-if="active === 'connections'" />
        <McpPanel v-else-if="active === 'mcp'" />
        <SkillsPanel v-else-if="active === 'skills'" />
        <PermissionsPanel v-else-if="active === 'permissions'" />
      </section>
    </div>
  </div>
</template>
