<script setup lang="ts">
import { onMounted, ref } from 'vue'
import type { ConnectionProfile } from '../lib/types'
import { connState, loadConnections, probeSaved, removeConnection } from '../stores/connections'
import ConnectionForm from './ConnectionForm.vue'

const editing = ref<ConnectionProfile | null>(null)
const showForm = ref(false)
const formKind = ref('redis')
const probeMessage = ref<Record<string, string>>({})

onMounted(loadConnections)

function startCreate(kind: string) {
  formKind.value = kind
  editing.value = null
  showForm.value = true
}

function startEdit(p: ConnectionProfile) {
  editing.value = p
  showForm.value = true
}

async function testSaved(id: string) {
  await probeSaved(id)
  const r = connState.probe
  probeMessage.value[id] = r ? (r.ok ? `✓ ${r.detail}` : `✕ ${r.error}`) : ''
}

async function remove(id: string) {
  await removeConnection(id)
}

function closeForm() {
  showForm.value = false
  editing.value = null
  connState.formError = ''
}
</script>

<template>
  <div>
    <div class="flex flex-col sm:flex-row sm:justify-between sm:items-start gap-2 mb-3">
      <p class="text-faint text-[11.5px] leading-5">凭据加密存储于 connections.json（0600），回显自动打码；Agent 的 Ops 工具共用这些配置。</p>
      <button class="h-7 px-3 rounded-lg border border-accent/40 bg-accent/10 text-accent font-mono text-[11px] shrink-0 self-start"
        @click="startCreate('redis')">＋ 新建连接</button>
    </div>

    <div class="overflow-x-auto -mx-1 px-1">
    <table class="w-full min-w-[640px] border-collapse font-mono text-[11.5px]">
      <thead>
        <tr class="text-faint">
          <th class="text-left font-medium py-1.5 px-2 border-b border-line-strong">类型</th>
          <th class="text-left font-medium py-1.5 px-2 border-b border-line-strong">名称</th>
          <th class="text-left font-medium py-1.5 px-2 border-b border-line-strong">目标</th>
          <th class="text-left font-medium py-1.5 px-2 border-b border-line-strong">凭据</th>
          <th class="text-right font-medium py-1.5 px-2 border-b border-line-strong">操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in connState.profiles" :key="p.id" class="border-b border-line">
          <td class="py-2 px-2 text-accent">{{ p.kind }}</td>
          <td class="py-2 px-2 text-ink">{{ p.name }}</td>
          <td class="py-2 px-2 text-muted">{{ p.host }}:{{ p.port || connState.defaultPorts[p.kind] }}<span v-if="p.database">/{{ p.database }}</span></td>
          <td class="py-2 px-2 text-faint">{{ p.has_password ? '••••••' : '无密码' }}</td>
          <td class="py-2 px-2 text-right whitespace-nowrap">
            <button class="mini-action" @click="testSaved(p.id)">测试</button>
            <button class="mini-action" @click="startEdit(p)">编辑</button>
            <button class="mini-action hover:!text-danger" @click="remove(p.id)">删除</button>
            <div v-if="probeMessage[p.id]" class="text-[10.5px] mt-1"
              :class="probeMessage[p.id].startsWith('✓') ? 'text-ok' : 'text-danger'">{{ probeMessage[p.id] }}</div>
          </td>
        </tr>
      </tbody>
    </table>
    </div>
    <div v-if="connState.profiles.length === 0 && !showForm" class="py-8 text-center text-faint text-xs">
      还没有连接，新建一个让 Agent 能排查数据库、缓存或远程主机
    </div>

    <ConnectionForm v-if="showForm" :editing="editing" :kind="formKind" @done="closeForm" @cancel="closeForm" />

    <p class="text-faint text-[11px] mt-4">Docker 不在此配置：使用本机 daemon，或通过环境变量 <span class="text-accent">DOCKER_HOST</span> 指定远端。</p>
  </div>
</template>

<style scoped>
.mini-action {
  @apply h-6 px-2.5 mx-0.5 rounded border border-line-strong bg-surface-2 text-muted font-mono text-[10.5px] hover:text-accent;
}
</style>
