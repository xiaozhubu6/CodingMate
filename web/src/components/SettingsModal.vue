<script setup lang="ts">
import { computed } from 'vue'
import { closeSettings, settingsUi, type SettingsTab } from '../stores/settings'
import ModelPanel from './ModelPanel.vue'
import ConnectionsPanel from './ConnectionsPanel.vue'
import PermissionsPanel from './PermissionsPanel.vue'

const tabs: { id: SettingsTab; label: string; icon: string }[] = [
  { id: 'model', label: '模型设置', icon: '◈' },
  { id: 'connections', label: '运维连接', icon: '⛁' },
  { id: 'permissions', label: '权限与沙箱', icon: '🛡' },
  { id: 'about', label: '关于', icon: 'ℹ' },
]
const active = computed(() => settingsUi.tab)
</script>

<template>
  <div v-if="settingsUi.open" class="absolute inset-0 z-30 bg-black/60 grid place-items-center" @click.self="closeSettings">
    <div class="w-[880px] h-[640px] bg-surface border border-line-strong rounded-[10px] overflow-hidden grid grid-cols-[190px_1fr]">
      <nav class="border-r border-line p-3.5 bg-surface-2">
        <div v-for="t in tabs" :key="t.id"
          class="h-[34px] px-3 rounded-[5px] flex items-center gap-2.5 text-[12.5px] cursor-pointer border"
          :class="active === t.id ? 'bg-surface-3 text-ink-strong border-line-strong' : 'text-muted border-transparent hover:text-ink'"
          @click="settingsUi.tab = t.id">
          <span>{{ t.icon }}</span>{{ t.label }}
        </div>
      </nav>
      <section class="p-5 overflow-y-auto">
        <div class="text-sm font-semibold text-ink-strong mb-1">{{ tabs.find((t) => t.id === active)?.label }}</div>
        <ModelPanel v-if="active === 'model'" />
        <ConnectionsPanel v-else-if="active === 'connections'" />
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
