<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, ApiError } from '../lib/api'
import type { McpServer } from '../lib/types'

const servers = ref<McpServer[]>([])
const problems = ref<string[]>([])
const errorMsg = ref('')
const probing = ref(false)
const restarting = ref<string | null>(null)
const showForm = ref(false)
const transport = ref<'stdio' | 'http'>('stdio')

const form = reactive({
  name: '',
  url: '',
  command: '',
  argsText: '',
  envText: '',
})

async function load(probe = false) {
  try {
    const data = await api.mcpList(probe)
    servers.value = data.servers
    problems.value = data.problems
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '加载失败'
  }
}

async function loadThenProbe() {
  errorMsg.value = ''
  await load(false)
  probing.value = true
  try {
    await load(true)
  } finally {
    probing.value = false
  }
}

onMounted(loadThenProbe)

function statusClass(status: string): string {
  if (status === 'healthy') return 'text-ok'
  if (status === 'not_loaded' || status === 'unknown') return 'text-faint'
  return 'text-warn'
}

function statusLabel(status: string): string {
  if (status === 'healthy') return '正常'
  if (status === 'not_loaded') return '未加载'
  if (status === 'unknown') return '待探测'
  if (status === 'down') return '宕机'
  if (status === 'unhealthy') return '异常'
  if (status === 'auth_required') return '需授权'
  return status
}

function buildConfig(): Record<string, unknown> {
  if (transport.value === 'http') {
    return { url: form.url, timeout: 30 }
  }
  return {
    command: form.command,
    args: form.argsText.split(/\s+/).filter(Boolean),
    env: form.envText
      ? Object.fromEntries(form.envText.split('\n').map((line) => line.split('=').map((s) => s.trim())))
      : {},
  }
}

async function add() {
  if (!form.name.trim()) {
    errorMsg.value = '服务器名不能为空（字母数字、点、下划线、连字符）'
    return
  }
  errorMsg.value = ''
  try {
    await api.mcpAdd(form.name.trim(), buildConfig())
    showForm.value = false
    form.name = form.url = form.command = form.argsText = form.envText = ''
    await loadThenProbe()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '添加失败'
  }
}

async function restart(name: string) {
  errorMsg.value = ''
  restarting.value = name
  const row = servers.value.find((s) => s.name === name)
  if (row) row.status = 'unknown'
  try {
    const result = await api.mcpRestart(name)
    if (row) row.status = String(result.status ?? 'healthy')
  } catch (err) {
    if (row) row.status = 'down'
    errorMsg.value = err instanceof ApiError ? err.message : '重启失败'
  } finally {
    restarting.value = null
  }
}

async function remove(name: string) {
  if (!window.confirm(`删除 MCP 服务器「${name}」？`)) return
  await api.mcpDelete(name)
  servers.value = servers.value.filter((s) => s.name !== name)
}
</script>

<template>
  <div>
    <p class="text-faint text-[11.5px] mb-3">
      MCP 服务器配置写入全局 <span class="font-mono">~/.codingagent/mcp.json</span>，保存后自动重连并把其工具注册给 Agent。
      <span v-if="probing" class="text-accent ml-1">正在探测连接…</span>
    </p>
    <div v-if="errorMsg" class="font-mono text-[11.5px] text-danger mb-3">{{ errorMsg }}</div>
    <div v-for="p in problems" :key="p" class="font-mono text-[11.5px] text-warn mb-2">⚠ {{ p }}</div>

    <div v-for="s in servers" :key="s.name"
      class="rounded-md border border-line bg-surface-2 px-3.5 py-3 mb-2 flex items-center gap-3">
      <span
        class="w-2 h-2 rounded-full shrink-0"
        :class="s.status === 'healthy' ? 'bg-ok' : (restarting === s.name || s.status === 'unknown' ? 'bg-accent animate-pulse' : 'bg-faint')"
      />
      <div class="flex-1 min-w-0">
        <div class="text-[13px] text-ink-strong font-medium">{{ s.name }}
          <span class="ml-2 font-mono text-[10.5px] text-faint">{{ s.transport }}</span>
        </div>
        <div class="font-mono text-[11px] text-muted truncate mt-0.5">
          {{ s.transport === 'http' ? s.url : [s.command, ...s.args].join(' ') }}
        </div>
      </div>
      <span class="font-mono text-[11px]" :class="statusClass(s.status)">{{ statusLabel(s.status) }}</span>
      <button class="mini" :disabled="restarting === s.name" @click="restart(s.name)">
        {{ restarting === s.name ? '重启中…' : '重启' }}
      </button>
      <button class="mini hover:!text-danger" @click="remove(s.name)">删除</button>
    </div>
    <div v-if="servers.length === 0 && !showForm" class="py-6 text-center text-faint text-xs">
      还没有 MCP 服务器
    </div>

    <div v-if="showForm" class="rounded-md border border-line-strong bg-bg p-4 mt-3">
      <div class="flex gap-2 mb-3">
        <button class="tab" :class="transport === 'stdio' ? 'tab-on' : ''" @click="transport = 'stdio'">stdio 进程</button>
        <button class="tab" :class="transport === 'http' ? 'tab-on' : ''" @click="transport = 'http'">HTTP/SSE</button>
      </div>
      <div class="fld"><label>服务器名</label><input v-model="form.name" placeholder="my-mcp" class="ctl" /></div>
      <template v-if="transport === 'http'">
        <div class="fld mt-3"><label>URL</label><input v-model="form.url" placeholder="https://example.com/sse" class="ctl" /></div>
      </template>
      <template v-else>
        <div class="fld mt-3"><label>启动命令</label><input v-model="form.command" placeholder="npx" class="ctl" /></div>
        <div class="fld mt-3"><label>参数（空格分隔）</label><input v-model="form.argsText" placeholder="-y my-mcp-server" class="ctl" /></div>
        <div class="fld mt-3"><label>环境变量（每行 KEY=VALUE，可留空）</label>
          <textarea v-model="form.envText" rows="2" class="ctl h-auto py-2" placeholder="API_KEY=xxx" />
        </div>
      </template>
      <div class="flex gap-2 mt-4">
        <span class="flex-1" />
        <button class="h-8 px-3.5 rounded-[5px] border border-line-strong bg-surface-2 text-muted font-mono text-[11.5px]" @click="showForm = false">取消</button>
        <button class="h-8 px-4 rounded-[5px] bg-accent/15 border border-accent/40 text-accent font-mono text-[11.5px]" @click="add">保存并重连</button>
      </div>
    </div>

    <button v-else class="mt-3 h-8 px-3.5 rounded-[5px] border border-accent/40 bg-accent/10 text-accent font-mono text-[11.5px]" @click="showForm = true">
      ＋ 添加 MCP 服务器
    </button>
  </div>
</template>

<style scoped>
.fld label { @apply block font-mono text-[10.5px] text-faint tracking-wide mb-1.5; }
.ctl { @apply w-full h-8 rounded-[5px] bg-surface border border-line-strong px-2.5 text-xs text-ink outline-none font-mono; }
.ctl:focus { border-color: rgba(94, 200, 248, 0.5); }
.mini { @apply h-6 px-2.5 rounded border border-line-strong bg-surface-2 text-muted font-mono text-[10.5px] hover:text-accent disabled:opacity-50; }
.tab { @apply h-7 px-3 rounded-[5px] font-mono text-[11.5px] text-muted border border-line bg-surface-2; }
.tab-on { @apply text-accent border-accent/50 bg-accent/10; }
</style>
