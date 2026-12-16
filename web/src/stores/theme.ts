import { reactive } from 'vue'

type Theme = 'dark' | 'light'
const STORAGE_KEY = 'codingmate-theme'

function initial(): Theme {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'dark' || saved === 'light') return saved
  // 兼容旧 key
  const legacy = localStorage.getItem('copilot-theme')
  if (legacy === 'dark' || legacy === 'light') return legacy
  return 'light'
}

interface ThemeUi {
  theme: Theme
}

export const themeUi = reactive<ThemeUi>({ theme: initial() })

function apply(theme: Theme) {
  document.documentElement.setAttribute('data-theme', theme)
}

export function initTheme(): void {
  apply(themeUi.theme)
}

export function toggleTheme(): void {
  themeUi.theme = themeUi.theme === 'dark' ? 'light' : 'dark'
  localStorage.setItem(STORAGE_KEY, themeUi.theme)
  apply(themeUi.theme)
}
