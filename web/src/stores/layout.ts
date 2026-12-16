import { reactive } from 'vue'

const STORAGE_KEY = 'codingmate-layout-v3'

export const LAYOUT_DEFAULTS = {
  workWidth: 320,
  commandHeight: 180,
  workCollapsed: false,
  commandCollapsed: true,
}

const LIMITS = {
  workWidth: { min: 240, max: 640 },
  commandHeight: { min: 88, max: 520 },
}

type SizeKey = 'workWidth' | 'commandHeight'

function clamp(key: SizeKey, value: number): number {
  const { min, max } = LIMITS[key]
  const viewportCap =
    key === 'commandHeight'
      ? Math.floor(window.innerHeight * 0.62)
      : Math.floor(window.innerWidth * 0.46)
  return Math.min(Math.max(min, Math.round(value)), Math.min(max, Math.max(min, viewportCap)))
}

function readSaved() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return { ...LAYOUT_DEFAULTS }
    const data = JSON.parse(raw) as Partial<typeof LAYOUT_DEFAULTS>
    return {
      workWidth: clamp('workWidth', Number(data.workWidth) || LAYOUT_DEFAULTS.workWidth),
      commandHeight: clamp('commandHeight', Number(data.commandHeight) || LAYOUT_DEFAULTS.commandHeight),
      workCollapsed:
        typeof data.workCollapsed === 'boolean' ? data.workCollapsed : LAYOUT_DEFAULTS.workCollapsed,
      commandCollapsed:
        typeof data.commandCollapsed === 'boolean'
          ? data.commandCollapsed
          : LAYOUT_DEFAULTS.commandCollapsed,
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
      workWidth: layout.workWidth,
      commandHeight: layout.commandHeight,
      workCollapsed: layout.workCollapsed,
      commandCollapsed: layout.commandCollapsed,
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

export function setWorkCollapsed(collapsed: boolean) {
  layout.workCollapsed = collapsed
  persist()
}

export function toggleWorkCollapsed() {
  setWorkCollapsed(!layout.workCollapsed)
}

export function setCommandCollapsed(collapsed: boolean) {
  layout.commandCollapsed = collapsed
  persist()
}

export function toggleCommandCollapsed() {
  setCommandCollapsed(!layout.commandCollapsed)
}

export function clampLayoutToViewport() {
  layout.workWidth = clamp('workWidth', layout.workWidth)
  layout.commandHeight = clamp('commandHeight', layout.commandHeight)
}
