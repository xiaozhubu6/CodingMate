import { reactive } from 'vue'

interface PaletteUi {
  open: boolean
  query: string
}

export const paletteUi = reactive<PaletteUi>({
  open: false,
  query: '',
})

export function openPalette(query = ''): void {
  paletteUi.query = query
  paletteUi.open = true
}

export function closePalette(): void {
  paletteUi.open = false
  paletteUi.query = ''
}

export function togglePalette(): void {
  if (paletteUi.open) closePalette()
  else openPalette()
}
