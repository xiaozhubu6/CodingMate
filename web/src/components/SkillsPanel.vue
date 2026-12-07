<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError } from '../lib/api'
import type { SkillInfo } from '../lib/types'

const skills = ref<SkillInfo[]>([])
const errorMsg = ref('')
const detail = ref<SkillInfo | null>(null)
const installSource = ref('')
const installing = ref(false)

async function load() {
  try {
    skills.value = (await api.skillsList()).skills
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '加载失败'
  }
}
onMounted(load)

async function openDetail(name: string) {
  try {
    detail.value = await api.skillDetail(name)
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '读取失败'
  }
}

async function pickFolder() {
  errorMsg.value = ''
  try {
    const { path } = await api.skillPickFolder()
    if (path) installSource.value = path
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '无法打开文件夹选择器'
  }
}

async function install() {
  if (!installSource.value.trim()) return
  installing.value = true
  errorMsg.value = ''
  try {
    await api.skillInstall(installSource.value.trim())
    installSource.value = ''
    await load()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '安装失败'
  } finally {
    installing.value = false
  }
}

async function uninstall(name: string) {
  if (!window.confirm(`卸载技能「${name}」？`)) return
  await api.skillUninstall(name)
  if (detail.value?.name === name) detail.value = null
  await load()
}
</script>

<template>
  <div>
    <p class="text-faint text-[11.5px] mb-3">
      技能是带 SKILL.md 的能力包，从本地目录安装到 <span class="font-mono">~/.codingagent/skills/</span>，安装后自动进入 Agent 的系统提示。
    </p>
    <div v-if="errorMsg" class="font-mono text-[11.5px] text-danger mb-3">{{ errorMsg }}</div>

    <!-- 详情抽屉 -->
    <div v-if="detail" class="rounded-md border border-line-strong bg-bg p-4 mb-3">
      <div class="flex items-center mb-2">
        <span class="text-ink-strong font-semibold text-[13px]">{{ detail.name }}</span>
        <span class="flex-1" />
        <button class="mini" @click="detail = null">关闭</button>
      </div>
      <p class="text-muted text-xs mb-2">{{ detail.description }}</p>
      <pre class="font-mono text-[11px] text-ink whitespace-pre-wrap bg-surface border border-line rounded p-3 max-h-56 overflow-y-auto">{{ detail.body }}</pre>
    </div>

    <div v-for="s in skills" :key="s.name"
      class="rounded-md border border-line bg-surface-2 px-3.5 py-3 mb-2 flex items-center gap-3">
      <div class="flex-1 min-w-0">
        <div class="text-[13px] text-ink-strong font-medium">{{ s.name }}</div>
        <div class="text-[11.5px] text-muted truncate mt-0.5">{{ s.description }}</div>
      </div>
      <button class="mini" @click="openDetail(s.name)">查看</button>
      <button class="mini hover:!text-danger" @click="uninstall(s.name)">卸载</button>
    </div>
    <div v-if="skills.length === 0" class="py-6 text-center text-faint text-xs">还没有技能</div>

    <div class="mt-4 rounded-md border border-line bg-surface-2 p-3.5">
      <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-2">从本地目录安装技能</label>
      <div class="flex items-center gap-2">
        <div class="flex-1 min-w-0 h-8 rounded-[5px] bg-bg border border-line-strong px-2.5 flex items-center font-mono text-xs">
          <span v-if="installSource" class="truncate text-ink" :title="installSource">{{ installSource }}</span>
          <span v-else class="text-faint">未选择文件夹</span>
        </div>
        <button class="h-8 px-3 rounded-[5px] bg-surface border border-line-strong text-muted font-mono text-[11.5px] hover:text-accent hover:border-accent/40"
          :disabled="installing" @click="pickFolder">选择文件夹…</button>
        <button class="h-8 px-4 rounded-[5px] bg-accent/15 border border-accent/40 text-accent font-mono text-[11.5px] disabled:opacity-50"
          :disabled="installing || !installSource" @click="install">
          {{ installing ? '安装中…' : '安装' }}
        </button>
      </div>
      <p class="font-mono text-[10.5px] text-faint mt-2">选择包含 SKILL.md 的目录，安装后复制到 ~/.codingagent/skills/</p>
    </div>
  </div>
</template>

<style scoped>
.mini {
  @apply h-6 px-2.5 rounded border border-line-strong bg-surface text-muted font-mono text-[10.5px] hover:text-accent;
}
</style>
