<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { app } from '../stores/app'
import { api } from '../lib/api'
import FileTree, { type TreeNode } from './FileTree.vue'
import { layout, toggleWorkCollapsed } from '../stores/layout'

type Tab = 'diff' | 'files'
type LineKind = 'add' | 'del' | 'ctx' | 'hunk'
type DiffLine = { kind: LineKind; text: string; no: string }
type DiffFile = { path: string; additions: number; deletions: number; lines: DiffLine[] }

const tab = ref<Tab>('diff')
const gitDiff = ref('')
const tree = ref<TreeNode[]>([])
const treeError = ref('')
const loading = ref(false)
const openPath = ref('')

const latestEdit = computed(() => {
  const edits = app.items.filter((i) => i.kind === 'tool' && (i.name === 'Edit' || i.name === 'Write') && i.done)
  return edits.length ? edits[edits.length - 1] : null
})

const editPath = computed(() => {
  const a = latestEdit.value?.args ?? {}
  return String(a.path ?? a.file_path ?? '')
})

const editFile = computed((): DiffFile | null => {
  const a = latestEdit.value?.args ?? {}
  const oldS = String(a.old_string ?? a.old ?? '')
  const newS = String(a.new_string ?? a.new ?? a.content ?? '')
  if (!oldS && !newS) return null
  const lines: DiffLine[] = []
  let additions = 0
  let deletions = 0
  if (oldS) {
    for (const text of oldS.split('\n')) {
      lines.push({ kind: 'del', text, no: '' })
      deletions += 1
    }
  }
  if (newS) {
    for (const text of newS.split('\n')) {
      lines.push({ kind: 'add', text, no: '' })
      additions += 1
    }
  }
  return {
    path: editPath.value || '最近编辑',
    additions,
    deletions,
    lines: lines.slice(0, 80),
  }
})

function stripPrefix(path: string): string {
  return path.replace(/^[ab]\//, '')
}

function shortPath(path: string): string {
  const parts = path.split('/').filter(Boolean)
  if (parts.length <= 2) return path
  return parts.slice(-2).join('/')
}

function parseUnifiedDiff(raw: string): DiffFile[] {
  const files: DiffFile[] = []
  let current: DiffFile | null = null
  let oldNo = 0
  let newNo = 0

  const ensure = (path: string) => {
    if (!current || (path && current.path !== path)) {
      current = { path: path || '变更', additions: 0, deletions: 0, lines: [] }
      files.push(current)
    }
    return current
  }

  for (const rawLine of raw.replace(/\r\n/g, '\n').split('\n')) {
    if (!rawLine && !current) continue

    if (rawLine.startsWith('diff --git ')) {
      const m = rawLine.match(/^diff --git a\/(.+?) b\/(.+)$/)
      current = { path: stripPrefix(m?.[2] || m?.[1] || '变更'), additions: 0, deletions: 0, lines: [] }
      files.push(current)
      continue
    }
    if (
      rawLine.startsWith('index ') ||
      rawLine.startsWith('similarity ') ||
      rawLine.startsWith('rename ') ||
      rawLine.startsWith('new file ') ||
      rawLine.startsWith('deleted file ') ||
      rawLine.startsWith('old mode ') ||
      rawLine.startsWith('new mode ') ||
      rawLine === '\\ No newline at end of file'
    ) {
      continue
    }
    if (rawLine.startsWith('--- ')) {
      continue
    }
    if (rawLine.startsWith('+++ ')) {
      const path = stripPrefix(rawLine.slice(4).replace(/\t.*$/, '').trim())
      if (path && path !== '/dev/null') ensure(path).path = path
      continue
    }
    if (rawLine.startsWith('@@')) {
      const m = rawLine.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$/)
      oldNo = m ? Number(m[1]) : 0
      newNo = m ? Number(m[2]) : 0
      const file = ensure(current?.path || '变更')
      const rest = (m?.[3] || '').trim()
      file.lines.push({ kind: 'hunk', text: rest ? `@@ ${rest}` : '@@', no: '' })
      continue
    }

    const file = ensure(current?.path || '变更')
    if (rawLine.startsWith('+')) {
      file.additions += 1
      file.lines.push({ kind: 'add', text: rawLine.slice(1), no: String(newNo++) })
      continue
    }
    if (rawLine.startsWith('-')) {
      file.deletions += 1
      file.lines.push({ kind: 'del', text: rawLine.slice(1), no: String(oldNo++) })
      continue
    }
    if (rawLine.startsWith(' ') || rawLine === '') {
      const text = rawLine.startsWith(' ') ? rawLine.slice(1) : ''
      file.lines.push({ kind: 'ctx', text, no: String(oldNo) })
      oldNo += 1
      newNo += 1
      continue
    }
    // 未知行：当上下文展示，避免整块回退成原始文本
    file.lines.push({ kind: 'ctx', text: rawLine, no: '' })
  }

  return files.filter((f) => f.lines.length > 0 || f.additions + f.deletions > 0)
}

const parsedFiles = computed((): DiffFile[] => {
  if (gitDiff.value.trim()) {
    const files = parseUnifiedDiff(gitDiff.value)
    if (files.length) {
      return files.slice(0, 40).map((f) => ({
        ...f,
        lines: f.lines.slice(0, 260),
      }))
    }
  }
  return editFile.value ? [editFile.value] : []
})

const activeFile = computed(() => {
  const files = parsedFiles.value
  if (!files.length) return null
  return files.find((f) => f.path === openPath.value) ?? files[0]
})

const totalStats = computed(() => {
  let additions = 0
  let deletions = 0
  for (const f of parsedFiles.value) {
    additions += f.additions
    deletions += f.deletions
  }
  return { additions, deletions, files: parsedFiles.value.length }
})

function countTreeFiles(nodes: TreeNode[]): number {
  let n = 0
  for (const node of nodes) {
    if (node.c?.length) n += countTreeFiles(node.c)
    else n += 1
  }
  return n
}

const treeFileCount = computed(() => countTreeFiles(tree.value))

watch(parsedFiles, (files) => {
  if (!files.length) {
    openPath.value = ''
    return
  }
  if (!files.some((f) => f.path === openPath.value)) {
    openPath.value = files[0].path
  }
})

async function refreshDiff() {
  try {
    const data = await api.gitDiff()
    gitDiff.value = typeof data.diff === 'string' ? data.diff : ''
  } catch {
    /* 保留已有内容，避免首屏竞态把面板清空 */
  }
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

watch(tab, (t) => {
  if (t === 'diff') void refreshDiff()
  if (t === 'files') void refreshTree()
})

watch(
  () => [app.currentSessionId, app.running, app.state?.workspace, app.sseConnected],
  () => {
    if (tab.value === 'diff') void refreshDiff()
  },
)

onMounted(() => {
  void refreshDiff()
  void refreshTree()
})
</script>

<template>
  <aside
    v-if="layout.workCollapsed"
    class="w-9 shrink-0 border-l border-line bg-surface flex flex-col items-center py-2 gap-2 min-h-0"
  >
    <button
      class="w-7 h-7 rounded-md border border-line text-faint hover:text-ink hover:border-accent/40 grid place-items-center text-[11px]"
      title="展开工作区"
      @click="toggleWorkCollapsed"
    >◂</button>
    <button
      class="writing-vertical text-[11px] tracking-wide"
      :class="tab === 'diff' ? 'text-accent font-medium' : 'text-faint hover:text-ink'"
      @click="tab = 'diff'; toggleWorkCollapsed()"
    >Diff{{ totalStats.files ? ` · ${totalStats.files}` : '' }}</button>
    <button
      class="writing-vertical text-[11px] tracking-wide"
      :class="tab === 'files' ? 'text-accent font-medium' : 'text-faint hover:text-ink'"
      @click="tab = 'files'; toggleWorkCollapsed()"
    >Files{{ treeFileCount ? ` · ${treeFileCount}` : '' }}</button>
  </aside>

  <aside
    v-else
    class="shrink-0 border-l border-line bg-surface flex flex-col min-h-0 min-w-0 overflow-hidden"
    :style="{ width: `${layout.workWidth}px` }"
  >
    <div class="h-10 flex items-end gap-0 px-3 border-b border-line">
      <button
        class="px-3 pb-2.5 text-xs font-medium border-b-[1.5px] -mb-px"
        :class="tab === 'diff' ? 'text-ink-strong border-accent' : 'text-faint border-transparent'"
        @click="tab = 'diff'"
      >Diff</button>
      <button
        class="px-3 pb-2.5 text-xs font-medium border-b-[1.5px] -mb-px"
        :class="tab === 'files' ? 'text-ink-strong border-accent' : 'text-faint border-transparent'"
        @click="tab = 'files'"
      >Files</button>
      <div class="ml-auto flex items-center gap-1.5 pb-1.5">
        <span v-if="tab === 'diff' && totalStats.files" class="text-[10px] text-faint tabular-nums">
          <span>{{ totalStats.files }} 文件</span>
          <span class="mx-1 text-line-strong">·</span>
          <span class="text-ok">+{{ totalStats.additions }}</span>
          <span class="mx-1 text-line-strong">·</span>
          <span class="text-danger">−{{ totalStats.deletions }}</span>
        </span>
        <span v-else-if="tab === 'files' && treeFileCount" class="text-[10px] text-faint tabular-nums">
          {{ treeFileCount }} 文件
        </span>
        <button
          class="h-[22px] px-2 rounded-md border border-line text-[11px] text-faint hover:text-ink"
          title="收起工作区"
          @click="toggleWorkCollapsed"
        >收起 ▸</button>
      </div>
    </div>

    <div v-if="tab === 'diff'" class="flex-1 min-h-0 flex flex-col">
      <template v-if="parsedFiles.length && activeFile">
        <div class="shrink-0 max-h-40 overflow-auto border-b border-line">
          <button
            v-for="file in parsedFiles"
            :key="file.path"
            class="w-full flex items-center gap-2 px-3 py-1.5 text-left hover:bg-surface-2 border-l-2 whitespace-nowrap overflow-hidden"
            :class="file.path === activeFile.path ? 'bg-accent/5 border-accent' : 'border-transparent'"
            @click="openPath = file.path"
          >
            <span class="min-w-0 flex-1 truncate text-[11.5px]" :class="file.path === activeFile.path ? 'text-ink-strong font-medium' : 'text-muted'" :title="file.path">{{ shortPath(file.path) }}</span>
            <span class="shrink-0 text-[10px] tabular-nums text-faint">
              <span class="text-ok">+{{ file.additions }}</span>
              <span class="mx-0.5 text-line-strong">/</span>
              <span class="text-danger">−{{ file.deletions }}</span>
            </span>
          </button>
        </div>
        <div class="flex-1 min-h-0 overflow-auto">
          <div class="sticky top-0 z-[1] px-3 py-2 bg-surface-2/95 backdrop-blur-sm border-b border-line overflow-hidden">
            <div class="truncate text-[11px] text-faint" :title="activeFile.path">{{ activeFile.path }}</div>
          </div>
          <div class="overflow-x-auto font-mono text-[11px] leading-[1.55]">
            <div
              v-for="(ln, i) in activeFile.lines"
              :key="i"
              class="flex min-w-max"
              :class="{
                'bg-ok/10 text-ok': ln.kind === 'add',
                'bg-danger/10 text-danger': ln.kind === 'del',
                'bg-surface-2 text-faint': ln.kind === 'hunk',
                'text-muted': ln.kind === 'ctx',
              }"
            >
              <span class="w-9 shrink-0 text-right pr-2 pl-1.5 text-faint/80 select-none tabular-nums border-r border-line/70">{{ ln.no }}</span>
              <span class="w-4 shrink-0 text-center select-none opacity-70">{{ ln.kind === 'add' ? '+' : ln.kind === 'del' ? '−' : ln.kind === 'hunk' ? '▸' : ' ' }}</span>
              <span class="pr-3 whitespace-pre">{{ ln.text || ' ' }}</span>
            </div>
          </div>
        </div>
      </template>
      <p v-else class="text-faint text-xs pt-8 px-4 text-center leading-relaxed">暂无 diff<br /><span class="text-[11px]">Agent 编辑文件后会显示在这里</span></p>
    </div>

    <div v-else class="flex-1 min-h-0 flex flex-col">
      <div class="shrink-0 px-3 py-2 border-b border-line flex items-center gap-2">
        <p class="text-[10.5px] text-faint flex-1">展开文件夹 · 悬停复制/删除 · 右键菜单</p>
        <button class="text-[10.5px] text-faint hover:text-accent" :disabled="loading" @click="refreshTree">刷新</button>
      </div>
      <div class="flex-1 overflow-auto px-1.5 py-2">
        <p v-if="loading" class="text-faint text-xs px-2">加载中…</p>
        <p v-else-if="treeError" class="text-danger text-xs px-2">{{ treeError }}</p>
        <FileTree v-else-if="tree.length" :nodes="tree" @changed="refreshTree" />
        <p v-else class="text-faint text-xs text-center pt-6">空工作区</p>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.writing-vertical {
  writing-mode: vertical-rl;
  text-orientation: mixed;
  letter-spacing: 0.08em;
  padding: 6px 0;
}
</style>
