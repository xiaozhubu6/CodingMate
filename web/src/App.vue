<script setup lang="ts">
import { computed, onMounted, onUnmounted, watch } from 'vue'
import { app, bootstrap } from './stores/app'
import { clampLayoutToViewport, layout, resetLayout, saveLayout, setLayout, toggleChatCollapsed } from './stores/layout'
import SplitHandle from './components/SplitHandle.vue'
import { closeSettings, openSettings, settingsUi } from './stores/settings'
import { closePalette, paletteUi, togglePalette } from './stores/palette'
import { ensureProject } from './stores/projects'
import { needsModelSetup } from './lib/modelSetup'
import { completeModelGuide, dismissModelGuide, modelGuide, showModelGuide } from './stores/modelGuide'
import { closeFile, editor, resetEditor, saveActive } from './stores/editor'
import { api } from './lib/api'
import WorkspaceGate from './components/WorkspaceGate.vue'
import ModelGate from './components/ModelGate.vue'
import TopBar from './components/TopBar.vue'
import ActivityBar from './components/ActivityBar.vue'
import ProjectTool from './components/ProjectTool.vue'
import SessionSidebar from './components/SessionSidebar.vue'
import EditorPane from './components/EditorPane.vue'
import ChatStream from './components/ChatStream.vue'
import WorkPanel from './components/WorkPanel.vue'
import StatusBar from './components/StatusBar.vue'
import SettingsModal from './components/SettingsModal.vue'
import CommandPalette from './components/CommandPalette.vue'

const showModelGuidePage = computed(
  () =>
    Boolean(app.state?.workspace_selected) &&
    needsModelSetup(app.model) &&
    !modelGuide.dismissed,
)

onMounted(() => {
  bootstrap().then(() => {
    if (app.state?.workspace_selected && app.state.workspace) {
      ensureProject(app.state.workspace, { expand: true })
    }
    if (app.state?.workspace_selected && needsModelSetup(app.model)) {
      showModelGuide()
    }
  })
  watch(
    () => app.state?.workspace_selected,
    (selected) => {
      if (!selected || !app.state?.workspace) {
        resetEditor()
        return
      }
      ensureProject(app.state.workspace, { expand: true })
      if (needsModelSetup(app.model)) showModelGuide()
    },
  )
  watch(
    () => app.state?.workspace,
    (workspace, prev) => {
      if (prev && workspace !== prev) resetEditor()
    },
  )
  watch(
    () => settingsUi.open,
    async (open) => {
      if (open) return
      try {
        app.model = await api.model()
        if (!needsModelSetup(app.model)) completeModelGuide()
      } catch {
        /* 关闭设置后刷新模型失败时保留当前状态 */
      }
    },
  )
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
  } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
    e.preventDefault()
    void saveActive().catch(() => {
      app.globalError = '保存失败'
    })
  } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'w') {
    if (editor.activePath) {
      e.preventDefault()
      closeFile(editor.activePath)
    }
  } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'b') {
    e.preventDefault()
    layout.leftCollapsed = !layout.leftCollapsed
    saveLayout()
  } else if (e.key === 'Escape') {
    if (paletteUi.open) closePalette()
    else if (settingsUi.open) closeSettings()
    else if (showModelGuidePage.value) dismissModelGuide()
  }
}
</script>

<template>
  <div class="h-screen grid grid-rows-[40px_1fr_24px] border border-line overflow-hidden bg-bg">
    <template v-if="!app.ready">
      <div class="col-span-full row-span-full grid place-items-center bg-bg">
        <p class="font-mono text-muted text-sm">正在连接 CodingMate<span class="cursor-blink">▌</span></p>
      </div>
    </template>

    <template v-else-if="app.authError">
      <div class="col-span-full row-span-full grid place-items-center bg-bg text-center px-6">
        <div>
          <p class="text-danger font-mono text-sm mb-2">✕ {{ app.authError }}</p>
          <p class="text-faint text-xs">本界面只接受桌面应用带 token 打开的入口，请从 CodingMate 应用启动。</p>
        </div>
      </div>
    </template>

    <template v-else-if="app.state?.workspace_selected === false">
      <div class="col-span-full row-span-full min-h-0">
        <WorkspaceGate />
      </div>
    </template>

    <template v-else-if="showModelGuidePage">
      <div class="col-span-full row-span-full min-h-0">
        <ModelGate />
      </div>
    </template>

    <template v-else>
      <TopBar />
      <div class="flex min-h-0 min-w-0 overflow-hidden">
        <ActivityBar />
        <div
          v-if="!layout.leftCollapsed"
          class="shrink-0 min-h-0 min-w-0 overflow-hidden"
          :style="{ width: `${layout.leftWidth}px` }"
        >
          <ProjectTool v-if="layout.leftTool === 'project'" />
          <SessionSidebar v-else-if="layout.leftTool === 'sessions'" />
          <WorkPanel v-else />
        </div>
        <SplitHandle
          v-if="!layout.leftCollapsed"
          axis="x"
          label="调整左侧工具窗口宽度"
          @drag="(d) => setLayout('leftWidth', layout.leftWidth + d)"
          @end="saveLayout"
          @reset="resetLayout('leftWidth')"
        />
        <div class="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden">
          <EditorPane />
        </div>
        <SplitHandle
          v-if="!layout.chatCollapsed"
          axis="x"
          label="调整 Agent 栏宽度"
          @drag="(d) => setLayout('chatWidth', layout.chatWidth - d)"
          @end="saveLayout"
          @reset="resetLayout('chatWidth')"
        />
        <div
          v-if="!layout.chatCollapsed"
          class="shrink-0 min-h-0 min-w-0 overflow-hidden"
          :style="{ width: `${layout.chatWidth}px` }"
        >
          <ChatStream />
        </div>
        <button
          v-else
          class="w-8 shrink-0 border-l border-line bg-surface text-[11px] text-muted hover:text-accent writing-vertical"
          title="展开 Agent"
          @click="toggleChatCollapsed"
        >Agent</button>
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
.writing-vertical {
  writing-mode: vertical-rl;
  text-orientation: mixed;
  letter-spacing: 0.08em;
}
</style>
