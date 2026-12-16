<script setup lang="ts">
import { reactive, watch } from 'vue'
import type { ConnectionDraft, ConnectionProfile } from '../lib/types'
import { connState, createConnection, emptyDraft, probeDraft, updateConnection } from '../stores/connections'

const props = defineProps<{ editing: ConnectionProfile | null; kind: string }>()
const emit = defineEmits<{ done: []; cancel: [] }>()

const form = reactive<ConnectionDraft>(emptyDraft(props.kind))

watch(
  () => props.editing,
  (p) => {
    if (p) {
      Object.assign(form, {
        kind: p.kind,
        name: p.name,
        host: p.host,
        port: p.port,
        username: p.username,
        password: '',
        database: p.database,
        extra: { ...p.extra },
      })
    } else {
      Object.assign(form, emptyDraft(props.kind))
    }
    connState.probe = null
  },
  { immediate: true },
)

watch(
  () => form.kind,
  (kind) => {
    if (!props.editing && !form.port) form.port = connState.defaultPorts[kind] ?? 0
  },
)

const needsAccount = () => form.kind !== 'es'
const needsDatabase = () => form.kind === 'mysql' || form.kind === 'postgres' || form.kind === 'redis'

async function test() {
  await probeDraft({ ...form })
}

async function save() {
  if (!form.name.trim()) {
    connState.formError = '连接名称不能为空'
    return
  }
  const ok = props.editing
    ? await updateConnection(props.editing.id, { ...form })
    : await createConnection({ ...form })
  if (ok) emit('done')
}
</script>

<template>
  <div class="rounded-md border border-line bg-bg p-4 mt-3">
    <div class="text-ink-strong text-[13px] font-semibold mb-3">
      {{ editing ? `编辑连接 · ${editing.name}` : '新建连接' }}
    </div>
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <div>
        <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-1">类型</label>
        <select v-model="form.kind" :disabled="!!editing" class="w-full h-8 rounded-[5px] bg-surface-2 border border-line-strong px-2.5 font-mono text-xs text-ink outline-none disabled:opacity-50">
          <option v-for="k in connState.kinds" :key="k" :value="k">{{ k }}</option>
        </select>
      </div>
      <div>
        <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-1">名称</label>
        <input v-model="form.name" placeholder="prod-redis" class="w-full h-8 rounded-[5px] bg-surface-2 border border-line-strong px-2.5 font-mono text-xs text-ink outline-none focus:border-accent/50" />
      </div>
      <div>
        <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-1">主机</label>
        <input v-model="form.host" class="w-full h-8 rounded-[5px] bg-surface-2 border border-line-strong px-2.5 font-mono text-xs text-ink outline-none focus:border-accent/50" />
      </div>
      <div>
        <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-1">端口</label>
        <input v-model.number="form.port" type="number" class="w-full h-8 rounded-[5px] bg-surface-2 border border-line-strong px-2.5 font-mono text-xs text-ink outline-none focus:border-accent/50" />
      </div>
      <div v-if="needsAccount()">
        <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-1">用户名</label>
        <input v-model="form.username" class="w-full h-8 rounded-[5px] bg-surface-2 border border-line-strong px-2.5 font-mono text-xs text-ink outline-none focus:border-accent/50" />
      </div>
      <div v-if="needsAccount()">
        <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-1">
          密码{{ editing ? '（留空保持不变）' : '' }}
        </label>
        <input v-model="form.password" type="password" class="w-full h-8 rounded-[5px] bg-surface-2 border border-line-strong px-2.5 font-mono text-xs text-ink outline-none focus:border-accent/50" />
      </div>
      <div v-if="needsDatabase()">
        <label class="block font-mono text-[10.5px] text-faint tracking-wide mb-1">数据库 / db</label>
        <input v-model="form.database" class="w-full h-8 rounded-[5px] bg-surface-2 border border-line-strong px-2.5 font-mono text-xs text-ink outline-none focus:border-accent/50" />
      </div>
    </div>

    <div v-if="connState.probe" class="mt-3 font-mono text-[11.5px]" :class="connState.probe.ok ? 'text-ok' : 'text-danger'">
      {{ connState.probe.ok ? `✓ 连通：${connState.probe.detail}` : `✕ ${connState.probe.error}` }}
    </div>
    <div v-if="connState.formError" class="mt-3 font-mono text-[11.5px] text-danger">{{ connState.formError }}</div>

    <div class="flex gap-2 mt-4">
      <button class="h-8 px-3.5 rounded-[5px] border border-line-strong bg-surface-2 text-accent font-mono text-[11.5px] hover:border-accent/50 disabled:opacity-50"
        :disabled="connState.probing" @click="test">
        {{ connState.probing ? '试连中…' : '测试连接' }}
      </button>
      <span class="flex-1" />
      <button class="h-8 px-3.5 rounded-[5px] border border-line-strong bg-surface-2 text-muted font-mono text-[11.5px] hover:text-ink" @click="emit('cancel')">
        取消
      </button>
      <button class="h-8 px-4 rounded-[5px] bg-accent/15 border border-accent/40 text-accent font-mono text-[11.5px] hover:bg-accent/25" @click="save">
        保存
      </button>
    </div>
  </div>
</template>
