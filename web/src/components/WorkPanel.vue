<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { app } from '../stores/app'
import { api } from '../lib/api'
type LineKind = 'add' | 'del' | 'ctx' | 'hunk'
type DiffLine = { kind: LineKind; text: string; no: string }
type DiffFile = { path: string; additions: number; deletions: number; lines: DiffLine[] }

const gitDiff = ref('')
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

watch(
  () => [app.currentSessionId, app.running, app.state?.workspace, app.sseConnected],
  () => {
    void refreshDiff()
  },
)

onMounted(() => {
  void refreshDiff()
})
</script>

<template>
  <aside class="w-full h-full bg-surface flex flex-col min-h-0 min-w-0 overflow-hidden border-r border-line">
    <div class="h-9 flex items-center gap-2 px-3 border-b border-line">
      <span class="text-[11px] font-semibold tracking-wide text-muted uppercase">更改</span>
      <span class="flex-1" />
      <span v-if="totalStats.files" class="text-[10px] text-faint tabular-nums">
        <span>{{ totalStats.files }} 文件</span>
        <span class="mx-1 text-line-strong">·</span>
        <span class="text-ok">+{{ totalStats.additions }}</span>
        <span class="mx-1 text-line-strong">·</span>
        <span class="text-danger">−{{ totalStats.deletions }}</span>
      </span>
      <button class="text-[11px] text-faint hover:text-accent" @click="refreshDiff">刷新</button>
    </div>

    <div class="flex-1 min-h-0 flex flex-col">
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
      <p v-else class="text-faint text-xs pt-8 px-4 text-center leading-relaxed">暂无更改<br /><span class="text-[11px]">Agent 编辑文件后会显示在这里</span></p>
    </div>
  </aside>
</template>
