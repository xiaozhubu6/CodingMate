import { computed, reactive } from 'vue'
import { api, ApiError } from '../lib/api'

export type EditorTab = {
  path: string
  content: string
  saved: string
  loading: boolean
  error: string
}

const MAX_CHARS = 512_000

export const editor = reactive({
  tabs: [] as EditorTab[],
  activePath: '',
})

export const activeTab = computed(() => editor.tabs.find((t) => t.path === editor.activePath) ?? null)

export function isDirty(tab: EditorTab | null | undefined): boolean {
  return Boolean(tab) && tab!.content !== tab!.saved
}

export function openEditorTab(tabs: EditorTab[], next: { path: string; content: string }): EditorTab[] {
  const existing = tabs.find((t) => t.path === next.path)
  if (existing) {
    return tabs.map((t) =>
      t.path === next.path
        ? { ...t, content: next.content, saved: next.content, loading: false, error: '' }
        : t,
    )
  }
  return [
    ...tabs,
    { path: next.path, content: next.content, saved: next.content, loading: false, error: '' },
  ]
}

export function closeEditorTab(
  tabs: EditorTab[],
  path: string,
  activePath: string,
): { tabs: EditorTab[]; activePath: string } {
  const index = tabs.findIndex((t) => t.path === path)
  const nextTabs = tabs.filter((t) => t.path !== path)
  if (!nextTabs.length) return { tabs: nextTabs, activePath: '' }
  if (activePath !== path) return { tabs: nextTabs, activePath }
  const neighbor = nextTabs[Math.min(index, nextTabs.length - 1)]
  return { tabs: nextTabs, activePath: neighbor.path }
}

export async function openFile(path: string): Promise<void> {
  const existing = editor.tabs.find((t) => t.path === path)
  if (existing && !existing.loading) {
    editor.activePath = path
    return
  }
  if (!existing) {
    editor.tabs.push({ path, content: '', saved: '', loading: true, error: '' })
  } else {
    existing.loading = true
    existing.error = ''
  }
  editor.activePath = path
  const tab = editor.tabs.find((t) => t.path === path)
  if (!tab) return
  try {
    const data = await api.filesContent(path)
    if (data.content.length > MAX_CHARS) {
      tab.content = ''
      tab.saved = ''
      tab.error = '文件过大，请用外部编辑器打开'
    } else {
      tab.content = data.content
      tab.saved = data.content
      tab.error = ''
    }
  } catch (err) {
    tab.error = err instanceof ApiError ? err.message : '无法打开文件'
  } finally {
    tab.loading = false
  }
}

export function setActiveContent(content: string): void {
  const tab = editor.tabs.find((t) => t.path === editor.activePath)
  if (tab) tab.content = content
}

export async function saveActive(): Promise<void> {
  const tab = editor.tabs.find((t) => t.path === editor.activePath)
  if (!tab || tab.loading || tab.error) return
  await api.filesSave(tab.path, tab.content)
  tab.saved = tab.content
}

export function closeFile(path: string): void {
  const tab = editor.tabs.find((t) => t.path === path)
  if (tab && isDirty(tab) && !window.confirm(`「${path}」尚未保存，确定关闭？`)) return
  const next = closeEditorTab(editor.tabs, path, editor.activePath)
  editor.tabs = next.tabs
  editor.activePath = next.activePath
}

export function resetEditor(): void {
  editor.tabs = []
  editor.activePath = ''
}
