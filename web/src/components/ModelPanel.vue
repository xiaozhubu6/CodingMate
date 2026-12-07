<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, ApiError } from '../lib/api'
import { app } from '../stores/app'

const form = reactive({ base_url: '', model: '', effort: 'high', api_key: '' })
const keyConfigured = ref(false)
const testing = ref(false)
const saving = ref(false)
const testResult = ref<{ ok: boolean; text: string } | null>(null)
const errorMsg = ref('')

const efforts = ['low', 'medium', 'high']

onMounted(async () => {
  const m = await api.model()
  form.base_url = m.base_url
  form.model = m.model
  form.effort = m.effort
  keyConfigured.value = m.key_configured
})

async function test() {
  testing.value = true
  testResult.value = null
  errorMsg.value = ''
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
  if (!form.model.trim()) {
    errorMsg.value = '模型不能为空'
    return
  }
  saving.value = true
  errorMsg.value = ''
  try {
    await api.setModel({ model: form.model.trim(), effort: form.effort })
    await api.setModelKey({ base_url: form.base_url, ...(form.api_key ? { api_key: form.api_key } : {}) })
    app.model = await api.model()
    keyConfigured.value = app.model.key_configured
    form.api_key = ''
    errorMsg.value = ''
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div>
    <p class="text-faint text-[11.5px] mb-4">单一 OpenAI 兼容协议，任意网关由 base_url 决定；配置写入 ~/.codingagent/config.json（0600）。</p>

    <div class="field">
      <label>BASE URL（留空走官方端点）</label>
      <input v-model="form.base_url" placeholder="https://api.openai.com/v1" class="ctl font-mono" />
    </div>
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <div class="field">
        <label>MODEL</label>
        <input v-model="form.model" class="ctl font-mono" />
      </div>
      <div class="field">
        <label>推理强度 EFFORT</label>
        <select v-model="form.effort" class="ctl font-mono">
          <option v-for="e in efforts" :key="e" :value="e">{{ e }}</option>
        </select>
      </div>
    </div>
    <div class="field">
      <label>API KEY{{ keyConfigured ? '（已配置，留空保持不变）' : '（也可改用环境变量 OPENAI_API_KEY）' }}</label>
      <input v-model="form.api_key" type="password" placeholder="sk-…" class="ctl font-mono" />
    </div>

    <div v-if="testResult" class="font-mono text-[11.5px] mt-1 mb-3" :class="testResult.ok ? 'text-ok' : 'text-danger'">
      {{ testResult.text }}
    </div>
    <div v-if="errorMsg" class="font-mono text-[11.5px] text-danger mt-1 mb-3">{{ errorMsg }}</div>

    <div class="flex gap-2 mt-2">
      <button class="h-8 px-3.5 rounded-[5px] border border-line-strong bg-surface-2 text-accent font-mono text-[11.5px] hover:border-accent/50 disabled:opacity-50"
        :disabled="testing || saving" @click="test">{{ testing ? '试连中…' : '测试连接' }}</button>
      <span class="flex-1" />
      <button class="h-8 px-5 rounded-[5px] bg-accent/15 border border-accent/40 text-accent font-mono text-[11.5px] hover:bg-accent/25 disabled:opacity-50"
        :disabled="saving" @click="save">保存</button>
    </div>
  </div>
</template>

<style scoped>
.field {
  @apply mb-4;
}
.field label {
  @apply block font-mono text-[10.5px] text-faint tracking-wide mb-1.5;
}
.ctl {
  @apply w-full h-8 rounded-[5px] bg-bg border border-line-strong px-2.5 text-xs text-ink outline-none;
}
.ctl:focus {
  border-color: rgba(94, 200, 248, 0.5);
}
</style>
