<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError } from '../lib/api'
import { app } from '../stores/app'

const modes = [
  { value: 'read_only', title: 'Ask · 只读', desc: '禁止一切写文件和命令执行，适合只做排查' },
  { value: 'workspace_write', title: 'Agent · 工作区可写', desc: '工作区内可改可执行，越界写与高危操作走审批' },
  { value: 'full_access', title: 'Auto · 自动执行', desc: '跳过工具确认自动跑；仍遵守你手动配置的 deny 规则' },
]
const current = ref(app.state?.permission_mode ?? 'workspace_write')
const sandboxOn = ref(false)
const sandboxAvailable = ref(false)
const errorMsg = ref('')

onMounted(async () => {
  const s = await api.getSandbox()
  sandboxOn.value = s.enabled
  sandboxAvailable.value = s.available
})

async function pickMode(value: string) {
  try {
    await api.setPermissionMode(value)
    current.value = value
    if (app.state) app.state.permission_mode = value
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '切换失败'
  }
}

async function toggleSandbox() {
  const next = !sandboxOn.value
  try {
    const r = await api.setSandbox(next)
    sandboxOn.value = r.enabled
    if (app.state) app.state.sandbox = r.enabled
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '沙箱切换失败'
  }
}
</script>

<template>
  <div>
    <p class="text-faint text-[11.5px] mb-4">权限模式决定工具调用的默认裁决；写操作仍可被规则引擎和审批令牌进一步约束。</p>

    <div class="flex flex-col gap-2 mb-5">
      <div v-for="m in modes" :key="m.value"
        class="border rounded-md px-3.5 py-2.5 flex gap-3 items-start cursor-pointer"
        :class="current === m.value ? 'border-accent/50 bg-accent/10' : 'border-line hover:border-line-strong'"
        @click="pickMode(m.value)">
        <span class="w-[13px] h-[13px] rounded-full border-[1.5px] mt-0.5 shrink-0"
          :class="current === m.value ? 'border-accent shadow-[inset_0_0_0_3px_var(--bg),inset_0_0_0_4px_var(--accent)]' : 'border-line-strong'" />
        <div>
          <div class="text-[12.5px] text-ink-strong font-semibold">{{ m.title }}</div>
          <div class="text-[11.5px] text-muted mt-0.5">{{ m.desc }}</div>
        </div>
      </div>
    </div>

    <div class="flex justify-between items-center py-2.5 border-t border-line">
      <div>
        <div class="text-[12.5px] text-ink">macOS 沙箱</div>
        <div class="text-[11px] text-faint mt-0.5">sandbox-exec 限制工作区外写入，不限制网络</div>
      </div>
      <button v-if="sandboxAvailable" class="w-[34px] h-[19px] rounded-[10px] relative border transition-colors shrink-0"
        :class="sandboxOn ? 'bg-ok/25 border-ok/50' : 'bg-surface-3 border-line-strong'"
        @click="toggleSandbox">
        <span class="absolute w-[13px] h-[13px] rounded-full top-[2px] transition-all"
          :class="sandboxOn ? 'left-[17px] bg-ok' : 'left-[2px] bg-muted'" />
      </button>
      <span v-else class="font-mono text-[11px] text-faint">当前平台不支持</span>
    </div>

    <p v-if="errorMsg" class="font-mono text-[11.5px] text-danger mt-3">{{ errorMsg }}</p>
  </div>
</template>
