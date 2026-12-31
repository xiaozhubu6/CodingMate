import { reactive } from 'vue'

interface ModelGuideUi {
  open: boolean
  dismissed: boolean
}

export const modelGuide = reactive<ModelGuideUi>({
  open: false,
  dismissed: false,
})

export function showModelGuide(): void {
  modelGuide.open = true
  modelGuide.dismissed = false
}

export function dismissModelGuide(): void {
  modelGuide.open = false
  modelGuide.dismissed = true
}

export function completeModelGuide(): void {
  modelGuide.open = false
  modelGuide.dismissed = false
}
