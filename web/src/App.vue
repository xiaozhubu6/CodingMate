<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { app, bootstrap } from './stores/app'
import { closeSettings, openSettings, settingsUi } from './stores/settings'
import { closePalette, paletteUi, togglePalette } from './stores/palette'
import TopBar from './components/TopBar.vue'
import SessionSidebar from './components/SessionSidebar.vue'
import ChatStream from './components/ChatStream.vue'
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
  <div class="relative h-dvh grid grid-rows-[44px_1fr_28px] border border-line overflow-hidden bg-bg">
    <template v-if="!app.ready">
      <div class="col-span-full row-span-full grid place-items-center bg-bg">
        <p class="font-mono text-muted text-sm">正在连接本地服务<span class="cursor-blink">▌</span></p>
      </div>
    </template>

    <template v-else-if="app.authError">
      <div class="col-span-full row-span-full grid place-items-center bg-bg text-center px-6">
        <div class="max-w-md">
          <p class="text-danger font-mono text-sm mb-2">✕ {{ app.authError }}</p>
          <p class="text-muted text-xs leading-6">本界面只接受桌面应用带 token 打开的入口，请从 codingagent 应用启动。</p>
        </div>
      </div>
    </template>

    <template v-else>
      <TopBar @toggle-sidebar="toggleSidebar" />

      <Transition name="fade">
        <div
          v-if="mobileSidebarOpen"
          class="fixed inset-0 z-30 bg-black/50 backdrop-blur-[1px] lg:hidden"
          @click="mobileSidebarOpen = false"
        />
      </Transition>

      <div class="flex min-h-0">
        <SessionSidebar
          :class="[
            'max-lg:fixed max-lg:inset-y-0 max-lg:left-0 max-lg:z-40 max-lg:w-[282px] max-lg:shadow-2xl max-lg:transition-transform max-lg:duration-200',
            mobileSidebarOpen ? 'max-lg:translate-x-0 max-lg:visible' : 'max-lg:-translate-x-full max-lg:invisible',
            desktopSidebarOpen ? 'lg:flex' : 'lg:hidden',
          ]"
          @navigate="mobileSidebarOpen = false"
          @close="mobileSidebarOpen = false"
        />
        <ChatStream />
      </div>
      <StatusBar />
      <SettingsModal />
      <CommandPalette />

      <Transition name="fade">
        <div
          v-if="app.globalError"
          class="fixed bottom-11 right-4 sm:right-6 z-[70] flex max-w-[calc(100vw-32px)] items-start gap-2 rounded-lg border border-danger/40 bg-surface px-3.5 py-2.5 text-xs leading-5 text-danger shadow-xl pop-in"
          role="alert"
        >
          <Icon name="alert" :size="15" class="mt-0.5 shrink-0" />
          <span class="break-words">{{ app.globalError }}</span>
          <button class="ml-1 shrink-0 text-faint hover:text-ink" aria-label="关闭错误提示" @click="app.globalError = ''">
            <Icon name="x" :size="14" />
          </button>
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
