import { reactive } from 'vue'

export type SettingsTab = 'models' | 'model' | 'connections' | 'mcp' | 'skills' | 'permissions' | 'about'

interface SettingsUi {
  open: boolean
  tab: SettingsTab
}

export const settingsUi = reactive<SettingsUi>({
  open: false,
  tab: 'models',
})

export function openSettings(tab: SettingsTab = 'models'): void {
  settingsUi.tab = tab
  settingsUi.open = true
}

export function closeSettings(): void {
  settingsUi.open = false
}
