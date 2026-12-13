// Сборка интерфейса и перенаправление локальных запросов к FastAPI при разработке.
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { guidePlugin } from './build/guide.js'

// В dev-режиме фронт ходит в backend через прокси — CORS не мешает.
export default defineConfig({
  plugins: [vue(), guidePlugin()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
