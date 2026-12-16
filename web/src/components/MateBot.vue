<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { app } from '../stores/app'

const props = withDefaults(
  defineProps<{
    size?: 'sm' | 'md'
    badge?: boolean
  }>(),
  { size: 'md', badge: false },
)

const root = ref<HTMLElement | null>(null)
const eyes = ref<HTMLElement | null>(null)
const blinking = ref(false)
const look = ref({ x: 0, y: 0 })
let blinkTimer: number | undefined
let lookHandler: ((e: MouseEvent) => void) | undefined

const talking = computed(() => app.running)
const max = computed(() => (props.size === 'sm' ? 2.4 : 3.4))

function applyLook() {
  if (!eyes.value || blinking.value) return
  const { x, y } = look.value
  eyes.value.style.transform = `translate(calc(-50% + ${x}px), calc(-50% + ${y}px))`
}

function onMove(e: MouseEvent) {
  const head = root.value?.querySelector('.mate-head') as HTMLElement | null
  if (!head || !eyes.value) return
  const r = head.getBoundingClientRect()
  const cx = r.left + r.width / 2
  const cy = r.top + r.height / 2
  const dx = e.clientX - cx
  const dy = e.clientY - cy
  const dist = Math.hypot(dx, dy) || 1
  const scale = Math.min(1, max.value / dist)
  look.value = { x: dx * scale, y: dy * scale }
  applyLook()
}

function blinkOnce(): Promise<void> {
  return new Promise((resolve) => {
    blinking.value = true
    if (eyes.value) eyes.value.style.transform = 'translate(-50%, -50%)'
    window.setTimeout(() => {
      blinking.value = false
      applyLook()
      resolve()
    }, 110)
  })
}

function scheduleBlink() {
  const wait = 2800 + Math.random() * 2700
  blinkTimer = window.setTimeout(async () => {
    await blinkOnce()
    if (Math.random() < 0.22) {
      await new Promise((r) => setTimeout(r, 120))
      await blinkOnce()
    }
    scheduleBlink()
  }, wait)
}

onMounted(() => {
  lookHandler = onMove
  window.addEventListener('mousemove', lookHandler)
  scheduleBlink()
})

onUnmounted(() => {
  if (lookHandler) window.removeEventListener('mousemove', lookHandler)
  if (blinkTimer) clearTimeout(blinkTimer)
})
</script>

<template>
  <div
    ref="root"
    class="mate-bot relative shrink-0"
    :class="size === 'sm' ? 'w-6 h-6' : 'w-[38px] h-[38px]'"
  >
    <div
      class="mate-face grid place-items-center bg-white shadow-[inset_0_0_0_1px_rgba(15,23,42,.08)]"
      :class="size === 'sm' ? 'w-6 h-6 rounded-lg' : 'w-[38px] h-[38px] rounded-[12px]'"
    >
      <div
        class="mate-head relative overflow-hidden bg-white border border-line"
        :class="size === 'sm' ? 'w-[15px] h-[14px] rounded-[50%/48%]' : 'w-6 h-[22px] rounded-[50%/48%]'"
        :style="talking ? { boxShadow: 'inset 0 -2px 0 rgba(15,23,42,.28)' } : undefined"
      >
        <div
          ref="eyes"
          class="mate-eyes absolute left-1/2 top-[48%] flex items-center justify-between"
          :class="[
            size === 'sm' ? 'w-[8.5px] h-[4.5px]' : 'w-[13px] h-[7px]',
            talking ? '!top-[46%]' : '',
          ]"
          style="transform: translate(-50%, -50%)"
        >
          <i
            class="mate-eye block bg-[#0f172a] origin-center transition-[height,border-radius,transform] duration-100"
            :class="[
              size === 'sm' ? 'w-[2.2px]' : 'w-[3.2px]',
              blinking ? '!h-[1.5px] !rounded' : talking ? (size === 'sm' ? 'h-[2.2px] rounded' : 'h-[3.5px] rounded') : size === 'sm' ? 'h-[4.5px] rounded-[1.5px]' : 'h-[7px] rounded-[3px_3px_2px_2px]',
              blinking ? '' : '-rotate-[6deg]',
            ]"
          />
          <i
            class="mate-eye block bg-[#0f172a] origin-center transition-[height,border-radius,transform] duration-100"
            :class="[
              size === 'sm' ? 'w-[2.2px]' : 'w-[3.2px]',
              blinking ? '!h-[1.5px] !rounded' : talking ? (size === 'sm' ? 'h-[2.2px] rounded' : 'h-[3.5px] rounded') : size === 'sm' ? 'h-[4.5px] rounded-[1.5px]' : 'h-[7px] rounded-[3px_3px_2px_2px]',
              blinking ? '' : 'rotate-[6deg]',
            ]"
          />
        </div>
      </div>
    </div>
    <div
      v-if="badge"
      class="absolute -right-0.5 -bottom-0.5 w-[13px] h-[13px] rounded grid place-items-center text-[7px] font-bold text-white bg-ok border-2 border-white"
    >M</div>
  </div>
</template>
