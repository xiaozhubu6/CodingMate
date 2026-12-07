<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { app, bootstrap } from './stores/app'
import { closeSettings, openSettings, settingsUi } from './stores/settings'
import { closePalette, paletteUi, togglePalette } from './stores/palette'
import TopBar from './components/TopBar.vue'
import SessionSidebar from './components/SessionSidebar.vue'
import ChatStream from './components/ChatStream.vue'
import StatusBar from './components/StatusBar.vue'
import SettingsModal from './components/SettingsModal.vue'
import CommandPalette from './components/CommandPalette.vue'

onMounted(() => {
  bootstrap()
  window.addEventListener('keydown', onKeydown)
})
onUnmounted(() => window.removeEventListener('keydown', onKeydown))

function onKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    togglePalette()
  } else if ((e.metaKey || e.ctrlKey) && e.key === ',') {
    e.preventDefault()
    openSettings()
  } else if (e.key === 'Escape') {
    if (paletteUi.open) closePalette()
    else if (settingsUi.open) closeSettings()
  }
}
</script>

<template>
  <div class="h-screen grid grid-rows-[38px_1fr_28px] border border-line overflow-hidden">
    <template v-if="!app.ready">
      <div class="col-span-full row-span-full grid place-items-center bg-bg">
        <p class="font-mono text-muted text-sm">正在连接本地服务<span class="cursor-blink">▌</span></p>
      </div>
    </template>

    <template v-else-if="app.authError">
      <div class="col-span-full row-span-full grid place-items-center bg-bg text-center px-6">
        <div>
          <p class="text-danger font-mono text-sm mb-2">✕ {{ app.authError }}</p>
          <p class="text-faint text-xs">本界面只接受桌面应用带 token 打开的入口，请从 codingagent 应用启动。</p>
        </div>
      </div>
    </template>

    <template v-else>
      <TopBar />
      <div class="flex min-h-0">
        <SessionSidebar />
        <ChatStream />
      </div>
      <StatusBar />
      <SettingsModal />
      <CommandPalette />
      <transition name="fade">
        <div v-if="app.globalError" class="fixed bottom-10 right-6 z-50 max-w-sm rounded-md border border-danger/40 bg-surface px-4 py-2.5 text-xs text-danger shadow-lg">
          {{ app.globalError }}
          <button class="ml-3 text-faint hover:text-ink" @click="app.globalError = ''">✕</button>
        </div>
      </transition>
    </template>
  </div>
</template>

<style scoped>
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
