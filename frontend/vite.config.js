// Сборка интерфейса и перенаправление локальных запросов к FastAPI при разработке.
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// В dev-режиме фронт ходит в backend через прокси — CORS не мешает.
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
