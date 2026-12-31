<script setup lang="ts">
import { computed, ref } from 'vue'
import { api } from '../lib/api'

export type TreeNode = { n: string; c?: TreeNode[] }

const props = defineProps<{
  nodes: TreeNode[]
  basePath?: string
  depth?: number
  activePath?: string
}>()

const emit = defineEmits<{
  changed: []
  open: [path: string]
}>()

const depth = computed(() => props.depth ?? 0)
const basePath = computed(() => props.basePath ?? '')

/** 体积过大的目录不展开子树，避免拖垮面板 */
const HEAVY = new Set([
  '.venv',
  'node_modules',
  '.pytest_cache',
  '__pycache__',
  '.mypy_cache',
  '.ruff_cache',
  '.tox',
  'dist',
  'build',
  '.git',
])

const expanded = ref<Set<string>>(new Set())
const menu = ref<{ path: string; x: number; y: number; isDir: boolean } | null>(null)
const toast = ref('')
const busy = ref('')

function pathOf(name: string) {
  return basePath.value ? `${basePath.value}/${name}` : name
}

function isDir(node: TreeNode) {
  return Array.isArray(node.c)
}

function canExpand(node: TreeNode) {
  return isDir(node) && !HEAVY.has(node.n) && (node.c?.length ?? 0) > 0
}

function toggle(path: string) {
  const next = new Set(expanded.value)
  if (next.has(path)) next.delete(path)
  else next.add(path)
  expanded.value = next
}

function openMenu(e: MouseEvent, path: string, dir: boolean) {
  e.preventDefault()
  e.stopPropagation()
  menu.value = { path, x: e.clientX, y: e.clientY, isDir: dir }
}

function closeMenu() {
  menu.value = null
}

async function copyPath(path: string) {
  closeMenu()
  try {
    await navigator.clipboard.writeText(path)
    toast.value = '已复制路径'
  } catch {
    toast.value = '复制失败'
  }
  window.setTimeout(() => (toast.value = ''), 1600)
}

async function removePath(path: string) {
  closeMenu()
  const ok = window.confirm(`确定删除？\n${path}`)
  if (!ok) return
  busy.value = path
  try {
    await api.filesDelete(path)
    emit('changed')
    toast.value = '已删除'
  } catch (err) {
    toast.value = err instanceof Error ? err.message : '删除失败'
  } finally {
    busy.value = ''
    window.setTimeout(() => (toast.value = ''), 2000)
  }
}
</script>

<template>
  <div class="relative select-none" @click="closeMenu">
    <ul class="space-y-px">
      <li v-for="node in nodes" :key="pathOf(node.n)">
        <div
          class="group flex items-center gap-0.5 h-7 pr-1 rounded-md hover:bg-surface-2"
          :class="!isDir(node) && props.activePath === pathOf(node.n) ? 'bg-accent/10' : ''"
          :style="{ paddingLeft: `${6 + depth * 12}px` }"
          @contextmenu="openMenu($event, pathOf(node.n), isDir(node))"
        >
          <button
            v-if="canExpand(node)"
            class="w-4 h-4 shrink-0 grid place-items-center text-[10px] text-faint hover:text-ink"
            @click.stop="toggle(pathOf(node.n))"
          >{{ expanded.has(pathOf(node.n)) ? '▾' : '▸' }}</button>
          <span v-else class="w-4 shrink-0" />

          <button
            class="min-w-0 flex-1 flex items-center gap-1.5 text-left truncate"
            :class="isDir(node) ? 'text-ink' : 'text-muted'"
            :title="pathOf(node.n)"
            @click.stop="isDir(node) ? (canExpand(node) ? toggle(pathOf(node.n)) : undefined) : emit('open', pathOf(node.n))"
          >
            <span class="shrink-0 text-[11px] opacity-70">{{ isDir(node) ? '📁' : '·' }}</span>
            <span class="truncate font-mono text-[11.5px]" :class="!isDir(node) && props.activePath === pathOf(node.n) ? 'text-ink-strong' : ''">{{ node.n }}</span>
            <span v-if="isDir(node) && HEAVY.has(node.n)" class="text-[9px] text-faint">略</span>
          </button>

          <div class="hidden group-hover:flex items-center gap-0.5 shrink-0">
            <button
              class="w-5 h-5 rounded text-[10px] text-faint hover:text-accent hover:bg-accent/10"
              title="复制路径"
              @click.stop="copyPath(pathOf(node.n))"
            >⧉</button>
            <button
              class="w-5 h-5 rounded text-[10px] text-faint hover:text-danger hover:bg-danger/10 disabled:opacity-40"
              title="删除"
              :disabled="busy === pathOf(node.n)"
              @click.stop="removePath(pathOf(node.n))"
            >✕</button>
          </div>
        </div>

        <FileTree
          v-if="canExpand(node) && expanded.has(pathOf(node.n))"
          :nodes="node.c || []"
          :base-path="pathOf(node.n)"
          :depth="depth + 1"
          :active-path="props.activePath"
          @changed="emit('changed')"
          @open="emit('open', $event)"
        />
      </li>
    </ul>

    <div
      v-if="menu"
      class="fixed z-50 min-w-[140px] rounded-lg border border-line bg-surface shadow-lg py-1 text-[12px]"
      :style="{ left: `${menu.x}px`, top: `${menu.y}px` }"
      @click.stop
    >
      <button class="w-full px-3 py-1.5 text-left hover:bg-surface-2 text-ink" @click="copyPath(menu.path)">复制路径</button>
      <button class="w-full px-3 py-1.5 text-left hover:bg-danger/10 text-danger" @click="removePath(menu.path)">删除</button>
    </div>

    <div
      v-if="toast"
      class="fixed bottom-16 right-6 z-50 px-3 py-1.5 rounded-md bg-ink-strong text-white text-[11px] shadow"
    >{{ toast }}</div>
  </div>
</template>
