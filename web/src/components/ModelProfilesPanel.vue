<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, ApiError } from '../lib/api'
import { app } from '../stores/app'
import type { ModelProfile } from '../lib/types'

const profiles = ref<ModelProfile[]>([])
const activeId = ref('')
const loading = ref(false)
const errorMsg = ref('')
const showForm = ref(false)
const editingId = ref<string | null>(null)
const testResult = ref<{ ok: boolean; text: string } | null>(null)
const testing = ref(false)

const form = reactive({ name: '', model: '', base_url: '', api_key: '', effort: 'high' })
const efforts = ['low', 'medium', 'high']

async function load() {
  loading.value = true
  try {
    const data = await api.modelProfiles()
    profiles.value = data.profiles
    activeId.value = data.active_id
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}
onMounted(load)

function resetForm() {
  form.name = ''
  form.model = ''
  form.base_url = ''
  form.api_key = ''
  form.effort = 'high'
  editingId.value = null
  testResult.value = null
}

function startCreate() {
  resetForm()
  showForm.value = true
}

function startEdit(p: ModelProfile) {
  editingId.value = p.id
  form.name = p.name
  form.model = p.model
  form.base_url = p.base_url
  form.api_key = ''
  form.effort = p.effort
  testResult.value = null
  showForm.value = true
}

async function test() {
  testing.value = true
  testResult.value = null
  try {
    const r = await api.testModel({
      model: form.model,
      base_url: form.base_url,
      api_key: form.api_key || undefined,
    })
    testResult.value = r.ok
      ? { ok: true, text: `✓ 连通 · 首 token ${r.latency_ms}ms · 回复「${r.reply}」` }
      : { ok: false, text: `✕ ${r.error}` }
  } catch (err) {
    testResult.value = { ok: false, text: `✕ ${err instanceof ApiError ? err.message : '试连失败'}` }
  } finally {
    testing.value = false
  }
}

async function save() {
  if (!form.name.trim() || !form.model.trim()) {
    errorMsg.value = '名称和模型名不能为空'
    return
  }
  errorMsg.value = ''
  try {
    if (editingId.value) {
      await api.updateModelProfile(editingId.value, { ...form })
    } else {
      await api.createModelProfile({ ...form })
    }
    showForm.value = false
    resetForm()
    await load()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '保存失败'
  }
}

async function activate(p: ModelProfile) {
  try {
    await api.activateModelProfile(p.id)
    activeId.value = p.id
    app.model = await api.model()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '激活失败'
  }
}

async function remove(p: ModelProfile) {
  if (!window.confirm(`删除模型档案「${p.name}」？`)) return
  await api.deleteModelProfile(p.id)
  await load()
}
</script>

<template>
  <div>
    <p class="text-faint text-[11.5px] mb-4">
      每个档案保存独立的网关地址、密钥与模型，激活后整体生效；密钥回显只显示是否已配置。
    </p>

    <div v-if="errorMsg" class="font-mono text-[11.5px] text-danger mb-3">{{ errorMsg }}</div>

    <!-- 档案列表 -->
    <div v-for="p in profiles" :key="p.id"
      class="rounded-md border mb-2 px-3.5 py-3 flex items-center gap-3"
      :class="p.id === activeId ? 'border-accent/50 bg-accent/10' : 'border-line bg-surface-2'">
      <button
        class="w-[14px] h-[14px] rounded-full border-[1.5px] shrink-0"
        :class="p.id === activeId ? 'border-accent shadow-[inset_0_0_0_3px_var(--bg),inset_0_0_0_4px_var(--accent)]' : 'border-line-strong'"
        :title="p.id === activeId ? '当前生效' : '点击激活'"
        @click="activate(p)"
      />
      <div class="min-w-0 flex-1">
        <div class="text-[13px] text-ink-strong font-medium">{{ p.name }}
          <span v-if="p.id === activeId" class="ml-2 text-[10.5px] font-mono text-accent">当前生效</span>
        </div>
        <div class="font-mono text-[11px] text-muted truncate mt-0.5">
          {{ p.model }} · {{ p.base_url || '默认网关' }} · {{ p.has_key ? '密钥已配置' : '无独立密钥' }}
        </div>
      </div>
      <button class="mini" @click="startEdit(p)">编辑</button>
      <button class="mini hover:!text-danger" @click="remove(p)">删除</button>
    </div>
    <div v-if="profiles.length === 0 && !showForm" class="py-6 text-center text-faint text-xs">
      还没有模型档案，新建一个以保存独立的网关和密钥
    </div>

    <!-- 表单 -->
    <div v-if="showForm" class="rounded-md border border-line-strong bg-bg p-4 mt-3">
      <div class="text-ink-strong text-[13px] font-semibold mb-3">{{ editingId ? '编辑档案' : '新建档案' }}</div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div class="fld"><label>档案名称</label><input v-model="form.name" placeholder="火山方舟" class="ctl" /></div>
        <div class="fld"><label>模型名 MODEL</label><input v-model="form.model" placeholder="ark-code-latest" class="ctl" /></div>
      </div>
      <div class="fld mt-3"><label>BASE URL（留空走默认）</label><input v-model="form.base_url" placeholder="https://api.openai.com/v1" class="ctl" /></div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-3">
        <div class="fld">
          <label>API KEY{{ editingId ? '（留空保持不变）' : '' }}</label>
          <input v-model="form.api_key" type="password" placeholder="sk-…" class="ctl" />
        </div>
        <div class="fld">
          <label>推理强度</label>
          <select v-model="form.effort" class="ctl"><option v-for="e in efforts" :key="e" :value="e">{{ e }}</option></select>
        </div>
      </div>

      <div v-if="testResult" class="font-mono text-[11.5px] mt-3" :class="testResult.ok ? 'text-ok' : 'text-danger'">{{ testResult.text }}</div>

      <div class="flex gap-2 mt-4">
        <button class="h-8 px-3.5 rounded-[5px] border border-line-strong bg-surface-2 text-accent font-mono text-[11.5px] disabled:opacity-50"
          :disabled="testing || !form.model" @click="test">{{ testing ? '试连中…' : '测试连接' }}</button>
        <span class="flex-1" />
        <button class="h-8 px-3.5 rounded-[5px] border border-line-strong bg-surface-2 text-muted font-mono text-[11.5px]" @click="showForm = false">取消</button>
        <button class="h-8 px-4 rounded-[5px] bg-accent/15 border border-accent/40 text-accent font-mono text-[11.5px]" @click="save">保存</button>
      </div>
    </div>

    <button v-else class="mt-3 h-8 px-3.5 rounded-[5px] border border-accent/40 bg-accent/10 text-accent font-mono text-[11.5px]" @click="startCreate">
      ＋ 新建模型档案
    </button>
  </div>
</template>

<style scoped>
.fld label {
  @apply block font-mono text-[10.5px] text-faint tracking-wide mb-1.5;
}
.ctl {
  @apply w-full h-8 rounded-[5px] bg-surface border border-line-strong px-2.5 text-xs text-ink outline-none font-mono;
}
.ctl:focus {
  border-color: rgba(94, 200, 248, 0.5);
}
.mini {
  @apply h-6 px-2.5 rounded border border-line-strong bg-surface-2 text-muted font-mono text-[10.5px] hover:text-accent;
}
</style>
