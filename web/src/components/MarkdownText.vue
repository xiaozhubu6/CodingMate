<script setup lang="ts">
import { computed } from 'vue'
import { marked } from 'marked'

marked.setOptions({ breaks: true, gfm: true })

const props = defineProps<{ source: string }>()

// 先转义原始 HTML，再交给 marked：模型输出里的 <script> 等只作为文本展示，
// 不引入完整 HTML sanitizer，保留 markdown 格式能力。
const html = computed(() => {
  const escaped = props.source
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
  return marked.parse(escaped, { async: false }) as string
})
</script>

<template>
  <div class="md-body" v-html="html" />
</template>
