<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { app, bootstrap } from './stores/app'
import { clampLayoutToViewport, layout, resetLayout, saveLayout, setLayout } from './stores/layout'
import SplitHandle from './components/SplitHandle.vue'
import { closeSettings, openSettings, settingsUi } from './stores/settings'
import { closePalette, paletteUi, togglePalette } from './stores/palette'
import { ensureProject } from './stores/projects'
import TopBar from './components/TopBar.vue'
import SessionSidebar from './components/SessionSidebar.vue'
import ChatStream from './components/ChatStream.vue'
import WorkPanel from './components/WorkPanel.vue'
import StatusBar from './components/StatusBar.vue'
import SettingsModal from './components/SettingsModal.vue'
import CommandPalette from './components/CommandPalette.vue'
import Icon from './components/Icon.vue'

const desktopSidebarOpen = ref(true)
const mobileSidebarOpen = ref(false)

function toggleSidebar() {
  if (window.matchMedia('(max-width: 1023px)').matches) {
    mobileSidebarOpen.value = !mobileSidebarOpen.value
  } else {
    desktopSidebarOpen.value = !desktopSidebarOpen.value
  }
}

onMounted(() => {
  bootstrap().then(() => {
    if (app.state?.workspace) ensureProject(app.state.workspace, { expand: true })
  })
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('resize', clampLayoutToViewport)
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', clampLayoutToViewport)
})

function onKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    togglePalette()
  } else if ((e.metaKey || e.ctrlKey) && e.key === ',') {
    e.preventDefault()
    openSettings()
  } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'b') {
    e.preventDefault()
    toggleSidebar()
  } else if (e.key === 'Escape') {
    if (paletteUi.open) closePalette()
    else if (settingsUi.open) closeSettings()
    else if (mobileSidebarOpen.value) mobileSidebarOpen.value = false
  }
}
</script>

<template>
  <div class="h-screen grid grid-rows-[48px_1fr_28px] border border-line overflow-hidden bg-bg">
    <template v-if="!app.ready">
      <div class="col-span-full row-span-full grid place-items-center bg-bg">
        <p class="font-mono text-muted text-sm">正在连接 CodingMate<span class="cursor-blink">▌</span></p>
      </div>
    </template>

    <template v-else-if="app.authError">
      <div class="col-span-full row-span-full grid place-items-center bg-bg text-center px-6">
        <div class="max-w-md">
          <p class="text-danger font-mono text-sm mb-2">✕ {{ app.authError }}</p>
          <p class="text-faint text-xs">本界面只接受桌面应用带 token 打开的入口，请从 CodingMate 应用启动。</p>
        </div>
      </div>
    </template>

    <template v-else>
      <TopBar />
      <div class="flex min-h-0 min-w-0 overflow-hidden">
        <SessionSidebar />
        <ChatStream />
        <SplitHandle
          v-if="!layout.workCollapsed"
          axis="x"
          label="调整文件栏宽度"
          @drag="(d) => setLayout('workWidth', layout.workWidth - d)"
          @end="saveLayout"
          @reset="resetLayout('workWidth')"
        />
        <WorkPanel />
      </div>
      <StatusBar />
      <SettingsModal />
      <CommandPalette />
      <transition name="fade">
        <div
          v-if="app.globalError"
          class="fixed bottom-10 right-6 z-50 max-w-sm rounded-md border border-danger/40 bg-surface px-4 py-2.5 text-xs text-danger shadow-lg"
        >
          {{ app.globalError }}
          <button class="ml-3 text-faint hover:text-ink" @click="app.globalError = ''">✕</button>
        </div>
      </Transition>
    </template>
  </div>
</template>

<style scoped>
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.18s ease;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
