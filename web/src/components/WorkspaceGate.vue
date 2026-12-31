<script setup lang="ts">
import { computed } from 'vue'
import { pickAndSwitchWorkspace, switchToWorkspace } from '../stores/app'
import { ensureProject, projects } from '../stores/projects'
import MateBot from './MateBot.vue'

const recent = computed(() => projects.list.slice().reverse())

async function openRecent(path: string) {
  await switchToWorkspace(path)
  ensureProject(path, { expand: true })
}

async function pickFolder() {
  await pickAndSwitchWorkspace()
}
</script>

<template>
  <div class="h-full min-h-screen grid place-items-center bg-bg px-6">
    <div class="w-full max-w-lg rounded-xl border border-line bg-surface p-6 shadow-lg">
      <div class="flex items-center gap-2 mb-4">
        <MateBot size="sm" />
        <div>
          <p class="text-[15px] font-semibold text-ink-strong">选择项目文件夹</p>
          <p class="text-xs text-muted mt-0.5">先指定要工作的目录，再开始对话。</p>
        </div>
      </div>
      <button
        class="w-full h-9 rounded-md border border-accent/40 bg-accent/10 text-accent text-sm font-medium hover:bg-accent/15"
        @click="pickFolder"
      >
        打开文件夹…
      </button>
      <div v-if="recent.length" class="mt-5">
        <p class="text-[11px] text-faint mb-2">最近项目</p>
        <button
          v-for="item in recent"
          :key="item.path"
          class="w-full text-left px-3 py-2 rounded-md hover:bg-surface-2 border border-transparent hover:border-line mb-1"
          @click="openRecent(item.path)"
        >
          <div class="text-[13px] text-ink-strong">{{ item.name }}</div>
          <div class="text-[11px] text-faint truncate">{{ item.path }}</div>
        </button>
      </div>
    </div>
  </div>
</template>
