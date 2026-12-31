import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 构建产物直接落到后端静态目录（后端唯一约定：入口 index.html）。
// dev 模式通过 proxy 把 /api、/ws 转发到本地 uvicorn，避免跨域和 token 泄漏到 vite 配置。
export default defineConfig({
  plugins: [vue()],
  base: './',
  test: {
    setupFiles: ['./src/test-setup.ts'],
  },
  build: {
    outDir: '../src/codingagent/server/web',
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8765',
        changeOrigin: true,
      },
      '/ws': {
        target: 'http://127.0.0.1:8765',
        changeOrigin: true,
      },
    },
  },
})
