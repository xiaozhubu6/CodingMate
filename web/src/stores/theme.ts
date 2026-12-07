import { reactive } from 'vue'

type Theme = 'dark' | 'light'
const STORAGE_KEY = 'copilot-theme'

function initial(): Theme {
  return localStorage.getItem(STORAGE_KEY) === 'light' ? 'light' : 'dark'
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
