import { reactive } from 'vue'

export type SettingsTab = 'model' | 'connections' | 'permissions' | 'about'

interface SettingsUi {
  open: boolean
  tab: SettingsTab
}

export const settingsUi = reactive<SettingsUi>({
  open: false,
  tab: 'model',
})

export function openSettings(tab: SettingsTab = 'model'): void {
  settingsUi.tab = tab
  settingsUi.open = true
}

export function closeSettings(): void {
  settingsUi.open = false
}
