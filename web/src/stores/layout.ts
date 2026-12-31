import { reactive } from 'vue'

const STORAGE_KEY = 'codingmate-layout-v4'

export type LeftTool = 'project' | 'sessions' | 'changes'

export const LAYOUT_DEFAULTS = {
  leftWidth: 260,
  chatWidth: 380,
  commandHeight: 180,
  leftCollapsed: false,
  chatCollapsed: false,
  commandCollapsed: true,
  leftTool: 'project' as LeftTool,
}

const LIMITS = {
  leftWidth: { min: 200, max: 480 },
  chatWidth: { min: 280, max: 640 },
  commandHeight: { min: 88, max: 520 },
}

type SizeKey = 'leftWidth' | 'chatWidth' | 'commandHeight'

function clamp(key: SizeKey, value: number): number {
  const { min, max } = LIMITS[key]
  const viewportCap =
    key === 'commandHeight'
      ? Math.floor(window.innerHeight * 0.62)
      : Math.floor(window.innerWidth * 0.46)
  return Math.min(Math.max(min, Math.round(value)), Math.min(max, Math.max(min, viewportCap)))
}

function isLeftTool(value: unknown): value is LeftTool {
  return value === 'project' || value === 'sessions' || value === 'changes'
}

function readSaved() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return { ...LAYOUT_DEFAULTS }
    const data = JSON.parse(raw) as Partial<typeof LAYOUT_DEFAULTS>
    return {
      leftWidth: clamp('leftWidth', Number(data.leftWidth) || LAYOUT_DEFAULTS.leftWidth),
      chatWidth: clamp('chatWidth', Number(data.chatWidth) || LAYOUT_DEFAULTS.chatWidth),
      commandHeight: clamp('commandHeight', Number(data.commandHeight) || LAYOUT_DEFAULTS.commandHeight),
      leftCollapsed:
        typeof data.leftCollapsed === 'boolean' ? data.leftCollapsed : LAYOUT_DEFAULTS.leftCollapsed,
      chatCollapsed:
        typeof data.chatCollapsed === 'boolean' ? data.chatCollapsed : LAYOUT_DEFAULTS.chatCollapsed,
      commandCollapsed:
        typeof data.commandCollapsed === 'boolean'
          ? data.commandCollapsed
          : LAYOUT_DEFAULTS.commandCollapsed,
      leftTool: isLeftTool(data.leftTool) ? data.leftTool : LAYOUT_DEFAULTS.leftTool,
    }
  } catch {
    return { ...LAYOUT_DEFAULTS }
  }
}

export const layout = reactive(readSaved())

function persist() {
  localStorage.setItem(
    STORAGE_KEY,
    JSON.stringify({
      leftWidth: layout.leftWidth,
      chatWidth: layout.chatWidth,
      commandHeight: layout.commandHeight,
      leftCollapsed: layout.leftCollapsed,
      chatCollapsed: layout.chatCollapsed,
      commandCollapsed: layout.commandCollapsed,
      leftTool: layout.leftTool,
    }),
  )
}

export function setLayout(key: SizeKey, value: number) {
  layout[key] = clamp(key, value)
}

export function saveLayout() {
  persist()
}

export function resetLayout(key: SizeKey) {
  layout[key] = LAYOUT_DEFAULTS[key]
  persist()
}

export function selectLeftTool(tool: LeftTool) {
  if (layout.leftTool === tool && !layout.leftCollapsed) {
    layout.leftCollapsed = true
  } else {
    layout.leftTool = tool
    layout.leftCollapsed = false
  }
  persist()
}

export function setChatCollapsed(collapsed: boolean) {
  layout.chatCollapsed = collapsed
  persist()
}

export function toggleChatCollapsed() {
  setChatCollapsed(!layout.chatCollapsed)
}

export function setCommandCollapsed(collapsed: boolean) {
  layout.commandCollapsed = collapsed
  persist()
}

export function toggleCommandCollapsed() {
  setCommandCollapsed(!layout.commandCollapsed)
}

export function clampLayoutToViewport() {
  layout.leftWidth = clamp('leftWidth', layout.leftWidth)
  layout.chatWidth = clamp('chatWidth', layout.chatWidth)
  layout.commandHeight = clamp('commandHeight', layout.commandHeight)
}
