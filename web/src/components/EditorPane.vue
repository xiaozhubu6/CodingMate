<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  activeTab,
  closeFile,
  editor,
  isDirty,
  saveActive,
  setActiveContent,
} from '../stores/editor'
import { ApiError } from '../lib/api'

const saving = ref(false)
const saveError = ref('')
const area = ref<HTMLTextAreaElement | null>(null)
const gutter = ref<HTMLElement | null>(null)

const lines = computed(() => {
  const text = activeTab.value?.content ?? ''
  return Math.max(1, text.split('\n').length)
})

const fileName = (path: string) => path.split('/').filter(Boolean).pop() ?? path

function syncScroll() {
  if (gutter.value && area.value) gutter.value.scrollTop = area.value.scrollTop
}

async function save() {
  if (!activeTab.value || saving.value) return
  saving.value = true
  saveError.value = ''
  try {
    await saveActive()
  } catch (err) {
    saveError.value = err instanceof ApiError ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}

function onKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
    e.preventDefault()
    void save()
  }
}

watch(
  () => editor.activePath,
  async () => {
    saveError.value = ''
    await nextTick()
    area.value?.focus()
  },
)

defineExpose({ save })
</script>

<template>
  <section class="flex-1 min-w-0 min-h-0 flex flex-col bg-bg">
    <div class="h-9 shrink-0 flex items-stretch overflow-x-auto border-b border-line bg-surface">
      <button
        v-for="tab in editor.tabs"
        :key="tab.path"
        class="group max-w-[180px] px-3 flex items-center gap-1.5 border-r border-line text-[12px] shrink-0"
        :class="tab.path === editor.activePath ? 'bg-bg text-ink-strong' : 'text-muted hover:bg-surface-2'"
        :title="tab.path"
        @click="editor.activePath = tab.path"
      >
        <span class="truncate">{{ fileName(tab.path) }}</span>
        <span v-if="isDirty(tab)" class="w-1.5 h-1.5 rounded-full bg-accent shrink-0" title="未保存" />
        <span
          class="w-4 h-4 rounded text-faint hover:text-ink hover:bg-surface-3 grid place-items-center text-[11px] opacity-0 group-hover:opacity-100"
          title="关闭"
          @click.stop="closeFile(tab.path)"
        >✕</span>
      </button>
      <div class="flex-1" />
      <button
        v-if="activeTab && !activeTab.error"
        class="h-full px-3 text-[11px] text-muted hover:text-accent disabled:opacity-40"
        :disabled="saving || !isDirty(activeTab)"
        @click="save"
      >{{ saving ? '保存中…' : '保存' }}</button>
    </div>

    <div v-if="!editor.tabs.length" class="flex-1 bg-bg" />

    <div v-else-if="activeTab?.loading" class="flex-1 grid place-items-center text-faint text-xs">正在打开…</div>
    <div v-else-if="activeTab?.error" class="flex-1 grid place-items-center text-danger text-xs px-6 text-center">
      {{ activeTab.error }}
    </div>
    <div v-else-if="activeTab" class="flex-1 min-h-0 flex overflow-hidden" @keydown="onKeydown">
      <div
        ref="gutter"
        class="w-12 shrink-0 overflow-hidden bg-surface-2 border-r border-line py-2 text-right pr-2 font-mono text-[12px] leading-[1.55] text-faint select-none"
      >
        <div v-for="n in lines" :key="n">{{ n }}</div>
      </div>
      <textarea
        ref="area"
        class="flex-1 min-w-0 h-full resize-none outline-none bg-bg text-ink font-mono text-[12.5px] leading-[1.55] px-3 py-2 whitespace-pre overflow-auto"
        :value="activeTab.content"
        spellcheck="false"
        @input="setActiveContent(($event.target as HTMLTextAreaElement).value)"
        @scroll="syncScroll"
      />
    </div>
    <p v-if="saveError" class="shrink-0 px-3 py-1 text-[11px] text-danger border-t border-line">{{ saveError }}</p>
  </section>
</template>
