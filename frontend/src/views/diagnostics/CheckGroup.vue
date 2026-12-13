<!-- Группа проверок с текстовыми статусами и рекомендациями по устранению проблем. -->
<script setup>
import { UiCard } from '../../shared/ui'

defineProps({ title: String, rows: Array })
const labels = { ok:'В норме', warning:'Внимание', error:'Ошибка', unknown:'Не проверено' }
</script>

<template>
  <UiCard :title="title" class="group">
    <div v-for="row in rows" :key="row.id" class="check">
      <div class="line">
        <strong>{{ row.title }}</strong>
        <span class="status" :data-state="row.status">{{ labels[row.status] || labels.unknown }}</span>
      </div>
      <p class="hint">{{ row.detail }}</p>
      <p v-if="row.hint" class="advice">{{ row.hint }}</p>
    </div>
  </UiCard>
</template>

<style scoped>
.group { padding:18px 20px 4px }
.group :deep(h2) { margin-bottom:12px; font-size:18px }
.check { border-top:1px solid var(--line); padding:13px 0; overflow-wrap:anywhere }
.line { display:flex; align-items:center; gap:8px; justify-content:space-between; margin-bottom:4px }
.status { flex-shrink:0; border-radius:5px; font-weight:bold; font-size:12px; padding:3px 8px; background:var(--soft); color:var(--muted) }
[data-state="ok"] { background:#e4f6ed; color:#176442 }
[data-state="warning"] { background:#fff1cf; color:#804300 }
[data-state="error"] { background:#ffeded; color:var(--danger) }
.advice { margin-top:6px; font-size:14px }
</style>
