<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'

const props = defineProps<{
  axis: 'x' | 'y'
  label: string
}>()

const emit = defineEmits<{
  drag: [delta: number]
  end: []
  reset: []
}>()

const dragging = ref(false)
let last = 0

function onPointerDown(e: PointerEvent) {
  if (e.button !== 0) return
  e.preventDefault()
  dragging.value = true
  last = props.axis === 'x' ? e.clientX : e.clientY
  const el = e.currentTarget as HTMLElement
  el.setPointerCapture(e.pointerId)
  document.body.style.cursor = props.axis === 'x' ? 'col-resize' : 'row-resize'
  document.body.style.userSelect = 'none'
}

function onPointerMove(e: PointerEvent) {
  if (!dragging.value) return
  const now = props.axis === 'x' ? e.clientX : e.clientY
  const delta = now - last
  last = now
  if (delta) emit('drag', delta)
}

function stop(e: PointerEvent) {
  if (!dragging.value) return
  dragging.value = false
  const el = e.currentTarget as HTMLElement
  if (el.hasPointerCapture(e.pointerId)) el.releasePointerCapture(e.pointerId)
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  emit('end')
}

onBeforeUnmount(() => {
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
})
</script>

<template>
  <div
    class="group relative z-10 shrink-0 touch-none"
    :class="axis === 'x' ? 'w-1.5 cursor-col-resize' : 'h-1.5 cursor-row-resize'"
    role="separator"
    :aria-orientation="axis === 'x' ? 'vertical' : 'horizontal'"
    :aria-label="label"
    :title="`${label} · 双击恢复默认`"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="stop"
    @pointercancel="stop"
    @dblclick="emit('reset')"
  >
    <span
      class="absolute bg-transparent group-hover:bg-accent/50 transition-colors"
      :class="[
        axis === 'x' ? 'inset-y-0 left-1/2 w-px -translate-x-1/2' : 'inset-x-0 top-1/2 h-px -translate-y-1/2',
        dragging ? '!bg-accent' : '',
      ]"
    />
  </div>
</template>
