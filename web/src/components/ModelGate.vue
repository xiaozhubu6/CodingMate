<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, ApiError } from '../lib/api'
import { app } from '../stores/app'
import { completeModelGuide, dismissModelGuide } from '../stores/modelGuide'
import MateBot from './MateBot.vue'

const form = reactive({ base_url: '', model: '', api_key: '' })
const testing = ref(false)
const saving = ref(false)
const testResult = ref<{ ok: boolean; text: string } | null>(null)
const errorMsg = ref('')

onMounted(async () => {
  const m = await api.model()
  form.base_url = m.base_url
  form.model = m.model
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
      ? { ok: true, text: `连通 · 首 token ${r.latency_ms}ms` }
      : { ok: false, text: r.error || '试连失败' }
  } catch (err) {
    testResult.value = { ok: false, text: err instanceof ApiError ? err.message : '试连失败' }
  } finally {
    testing.value = false
  }
}

async function save() {
  if (!form.model.trim()) {
    errorMsg.value = '请填写模型名称'
    return
  }
  if (!form.api_key.trim()) {
    errorMsg.value = '请填写 API Key'
    return
  }
  saving.value = true
  errorMsg.value = ''
  try {
    await api.setModel({ model: form.model.trim() })
    await api.setModelKey({
      base_url: form.base_url,
      api_key: form.api_key.trim(),
      model: form.model.trim(),
    })
    app.model = await api.model()
    if (!app.model.key_configured) {
      errorMsg.value = '密钥尚未生效，请检查后再保存'
      return
    }
    completeModelGuide()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="h-full min-h-0 grid place-items-center bg-bg px-6">
    <div class="w-full max-w-lg rounded-xl border border-line bg-surface p-6 shadow-lg">
      <div class="flex items-center gap-2 mb-4">
        <MateBot size="sm" />
        <div>
          <p class="text-[15px] font-semibold text-ink-strong">先配置模型</p>
          <p class="text-xs text-muted mt-0.5">填好 API Key 和模型名后，才能开始对话和改代码。</p>
        </div>
      </div>

      <ol class="text-[12px] text-muted space-y-1 mb-4 list-decimal pl-4">
        <li>填写网关地址，官方接口可留空</li>
        <li>填写模型名和 API Key</li>
        <li>可先测试连接，再保存进入工作台</li>
      </ol>

      <label class="block text-[11px] text-faint mb-1">BASE URL</label>
      <input
        v-model="form.base_url"
        class="w-full h-8 mb-3 rounded-md bg-bg border border-line-strong px-2.5 text-xs font-mono text-ink outline-none focus:border-accent/50"
        placeholder="https://api.openai.com/v1"
      />
      <label class="block text-[11px] text-faint mb-1">模型</label>
      <input
        v-model="form.model"
        class="w-full h-8 mb-3 rounded-md bg-bg border border-line-strong px-2.5 text-xs font-mono text-ink outline-none focus:border-accent/50"
        placeholder="gpt-4o"
      />
      <label class="block text-[11px] text-faint mb-1">API Key</label>
      <input
        v-model="form.api_key"
        type="password"
        class="w-full h-8 mb-3 rounded-md bg-bg border border-line-strong px-2.5 text-xs font-mono text-ink outline-none focus:border-accent/50"
        placeholder="sk-…"
        autocomplete="off"
      />

      <p v-if="testResult" class="text-[12px] mb-2" :class="testResult.ok ? 'text-ok' : 'text-danger'">
        {{ testResult.text }}
      </p>
      <p v-if="errorMsg" class="text-[12px] text-danger mb-2">{{ errorMsg }}</p>

      <div class="flex items-center gap-2 mt-2">
        <button
          class="h-8 px-3 rounded-md border border-line text-xs text-muted hover:text-ink disabled:opacity-50"
          :disabled="testing || saving"
          @click="test"
        >{{ testing ? '测试中…' : '测试连接' }}</button>
        <span class="flex-1" />
        <button
          class="h-8 px-3 rounded-md text-xs text-faint hover:text-ink"
          @click="dismissModelGuide"
        >先进入工作台</button>
        <button
          class="h-8 px-4 rounded-md bg-accent text-white text-xs font-medium disabled:opacity-50"
          :disabled="saving"
          @click="save"
        >{{ saving ? '保存中…' : '保存并开始' }}</button>
      </div>
    </div>
  </div>
</template>
