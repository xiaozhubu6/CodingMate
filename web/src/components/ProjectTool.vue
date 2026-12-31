<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../lib/api'
import { app, closeCurrentWorkspace, pickAndSwitchWorkspace, switchToWorkspace } from '../stores/app'
import { closeProject, ensureProject, listOpenProjects } from '../stores/projects'
import { editor, openFile } from '../stores/editor'
import FileTree, { type TreeNode } from './FileTree.vue'

const tree = ref<TreeNode[]>([])
const treeError = ref('')
const loading = ref(false)

const currentPath = computed(() => app.state?.workspace ?? '')
const currentName = computed(() => currentPath.value.split('/').filter(Boolean).pop() ?? '—')

const projectList = computed(() => {
  const list = [...listOpenProjects()]
  if (currentPath.value && !list.some((p) => p.path === currentPath.value)) {
    list.push({
      path: currentPath.value,
      name: currentName.value,
      expanded: true,
      open: true,
    })
  }
  return list
})

function countTreeFiles(nodes: TreeNode[]): number {
  let n = 0
  for (const node of nodes) {
    if (node.c?.length) n += countTreeFiles(node.c)
    else n += 1
  }
  return n
}

async function refreshTree() {
  loading.value = true
  treeError.value = ''
  try {
    const data = await api.filesTree()
    tree.value = (data.tree as TreeNode[]) ?? []
  } catch (err) {
    treeError.value = err instanceof Error ? err.message : '无法加载文件树'
    tree.value = []
  } finally {
    loading.value = false
  }
}

async function openProject() {
  if (app.running) return
  await pickAndSwitchWorkspace()
  if (app.state?.workspace) ensureProject(app.state.workspace, { expand: true })
}

async function activateProject(path: string) {
  if (app.running && path !== currentPath.value) return
  await switchToWorkspace(path)
}

async function dropProject(path: string) {
  if (app.running) return
  const remaining = listOpenProjects().filter((p) => p.path !== path)
  if (path === currentPath.value) {
    if (remaining.length) {
      await switchToWorkspace(remaining[remaining.length - 1].path)
    } else {
      await closeCurrentWorkspace()
    }
  }
  closeProject(path)
}

watch(
  () => [app.state?.workspace, app.sseConnected],
  () => {
    void refreshTree()
  },
)

onMounted(() => {
  void refreshTree()
})
</script>

<template>
  <aside class="w-full h-full flex flex-col min-h-0 bg-surface border-r border-line">
    <div class="h-9 shrink-0 flex items-center gap-2 px-3 border-b border-line">
      <span class="text-[11px] font-semibold tracking-wide text-muted uppercase">项目</span>
      <span class="flex-1" />
      <span v-if="tree.length" class="text-[10px] text-faint tabular-nums">{{ countTreeFiles(tree) }} 文件</span>
      <button
        class="h-[22px] px-2 rounded-md border border-line text-[11px] text-muted hover:text-accent disabled:opacity-40"
        title="打开项目"
        :disabled="app.running"
        @click="openProject"
      >打开项目</button>
      <button class="text-[11px] text-faint hover:text-accent" :disabled="loading" @click="refreshTree">刷新</button>
    </div>

    <div v-if="projectList.length" class="shrink-0 border-b border-line px-1.5 py-1.5">
      <div
        v-for="p in projectList"
        :key="p.path"
        class="w-full h-7 flex items-center gap-1.5 px-1.5 rounded-md text-[12.5px]"
        :class="p.path === currentPath ? 'bg-accent/10 text-ink-strong' : 'text-ink hover:bg-surface-2'"
        :title="p.path"
      >
        <button
          class="flex-1 min-w-0 h-full flex items-center gap-1.5 text-left disabled:opacity-50"
          :disabled="app.running && p.path !== currentPath"
          @click="activateProject(p.path)"
        >
          <span class="w-[13px] h-2.5 border-[1.5px] border-accent rounded-[2px] shrink-0 relative opacity-80">
            <span class="absolute -left-px -top-1 w-1.5 h-[3px] border-[1.5px] border-accent border-b-0 rounded-t-[2px]" />
          </span>
          <span class="flex-1 truncate">{{ p.name }}</span>
          <i v-if="p.path === currentPath" class="w-1.5 h-1.5 rounded-full bg-ok shrink-0" title="当前项目" />
        </button>
        <button
          class="text-faint hover:text-danger text-[11px] px-1 shrink-0 disabled:opacity-40"
          title="关闭项目"
          :disabled="app.running"
          @click.stop="dropProject(p.path)"
        >✕</button>
      </div>
    </div>

    <div class="flex-1 overflow-auto px-1 py-1.5">
      <p v-if="loading" class="text-faint text-xs px-2 py-2">加载中…</p>
      <p v-else-if="treeError" class="text-danger text-xs px-2 py-2">{{ treeError }}</p>
      <FileTree
        v-else-if="tree.length"
        :nodes="tree"
        :active-path="editor.activePath"
        @changed="refreshTree"
        @open="openFile"
      />
      <p v-else class="text-faint text-xs text-center pt-8">空工作区</p>
    </div>
  </aside>
</template>
