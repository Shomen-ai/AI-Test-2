<!-- Состояние сервера по запросу администратора и скачивание последнего отчёта. -->
<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api } from '../api'
import { UiCheckbox, UiAlert, UiButton, UiCard } from '../shared/ui'
import CheckGroup from './diagnostics/CheckGroup.vue'
import QueueStatus from './diagnostics/QueueStatus.vue'

const report = ref(null)
const busy = ref(false)
const error = ref('')
const issuesOnly = ref(false)
const controller = new AbortController()

const checks = computed(() => report.value?.checks || [])
const healthy = computed(() => checks.value.filter(check => check.status === 'ok').length)
const issues = computed(() => checks.value.length - healthy.value)
const groups = computed(() => {
  const result = new Map()
  for (const check of checks.value) {
    if (issuesOnly.value && check.status === 'ok') continue
    if (!result.has(check.group)) result.set(check.group, [])
    result.get(check.group).push(check)
  }
  return result
})

async function refresh() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    report.value = await api('/admin/diagnostics', { signal: controller.signal })
    if (!issues.value) issuesOnly.value = false
  } catch (e) {
    report.value = null
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    busy.value = false
  }
}

function download() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report.value, null, 2)], { type:'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'diagnostics-' + report.value.checked_at.slice(0, 10) + '.json'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

onMounted(refresh)
onUnmounted(() => controller.abort())
</script>

<template>
  <main class="page diagnostics" :aria-busy="busy">
    <header>
      <div>
        <h1>Диагностика системы</h1>
        <p v-if="report" class="hint">Проверено {{ new Date(report.checked_at).toLocaleString('ru-RU') }}</p>
      </div>
      <div class="actions">
        <UiButton variant="secondary" :disabled="!report || busy" @click="download">Скачать JSON</UiButton>
        <UiButton :loading="busy" @click="refresh">{{ busy ? 'Проверяем…' : 'Проверить всё' }}</UiButton>
      </div>
    </header>
    <UiAlert v-if="error" type="error">Не удалось получить отчёт. {{ error }}</UiAlert>
    <template v-if="report">
      <div class="summary">
        <strong role="status">В норме {{ healthy }} из {{ checks.length }}</strong>
        <UiCheckbox v-if="issues" v-model="issuesOnly" :label="'Только требующие внимания (' + issues + ')'" />
        <router-link to="/guide/setup">Как настроить окружение</router-link>
      </div>
      <QueueStatus v-if="!issuesOnly && report.queues?.length" :queues="report.queues" />
      <div class="groups" :class="{ complete: !issuesOnly }">
        <CheckGroup v-for="[title, rows] in groups" :key="title" :title="title" :rows="rows" />
        <UiCard v-if="!issuesOnly" class="models" title="Локальные модели">
          <p class="hint">Проверка показывает файлы GGUF и состояние памяти. Генерация не запускается.</p>
          <p v-if="!report.models.length">Модели не найдены. Проверьте каталог MODELS_DIR.</p>
          <div v-for="model in report.models" :key="model.name" class="model-row">
            <strong>{{ model.name }}</strong>
            <span>{{ model.size_mb }} МБ</span>
            <span>{{ model.loaded ? 'В памяти' : 'На диске' }}</span>
          </div>
          <router-link to="/admin">Перейти к настройкам модели</router-link>
        </UiCard>
      </div>
    </template>
    <p class="hint">Отчёт содержит имена файлов моделей и сведения о сервере. Храните его внутри контура.</p>
  </main>
</template>

<style scoped>
.diagnostics,.models { display:grid; gap:18px }
header,.summary,.actions,.model-row { display:flex; align-items:center; flex-wrap:wrap; gap:12px }
header { justify-content:space-between }
.summary { background:#e6edfa; padding:13px 18px; border-radius:var(--radius); color:var(--navy); gap:18px }
.summary label { cursor:pointer; font-size:14px }
.summary a { margin-left:auto }
.groups { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(445px,100%),1fr)); gap:18px; align-items:start }
.models { padding:20px; gap:10px }
.model-row { padding:12px 0; border-top:1px solid var(--line); font-size:14px; color:var(--muted) }
.model-row strong { margin-right:auto; overflow-wrap:anywhere; color:var(--ink) }
@media(min-width:960px) {
  .complete > :first-child { grid-row:span 2 }
  .complete .models { grid-column:1/-1 }
}
@media(max-width:640px) {
  .summary { gap:8px; align-items:start; flex-direction:column }
  .summary a { margin:0 }
  .actions { gap:6px }
}
</style>
