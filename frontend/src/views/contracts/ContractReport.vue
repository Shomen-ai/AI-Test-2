<!-- Текст из документов и вывод модели отображаем без интерпретации разметки. -->
<script setup lang="ts">
import { UiAlert, UiButton, UiCard } from '../../shared/ui'
import { roles, type Fragment, type Report } from './jobs'

const { report } = defineProps<{ report: Report }>()

function source(item: Fragment) {
  return [roles[item.role], item.document, item.page && 'стр. ' + item.page,
    item.clause && (item.clause === 'Без номера' ? item.clause : 'п. ' + item.clause)].filter(Boolean).join(' · ')
}

function save(ext: 'md' | 'json') {
  const content = ext === 'md' ? report.markdown : JSON.stringify(report, null, 2)
  const type = ext === 'md' ? 'text/markdown;charset=utf-8' : 'application/json'
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([content], { type }))
  link.download = 'contract-report.' + ext
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
</script>

<template>
  <section class="report" aria-label="Результат проверки">
    <header>
      <h2>Результат проверки</h2>
      <UiButton variant="secondary" @click="save('md')">Скачать Markdown</UiButton>
      <UiButton variant="secondary" @click="save('json')">Скачать JSON</UiButton>
    </header>
    <p>{{ report.summary }}</p>
    <UiAlert type="warning">
      Внешние источники не проверялись. Сверьте цитаты и выводы с оригиналами документов.
      <span v-for="(warning, i) in report.warnings" :key="i">{{ warning }}</span>
    </UiAlert>
    <UiCard v-if="report.ai_summary" title="Замечания, выбранные ИИ">
      <small v-if="report.model">{{ report.model }}</small>
      <p class="text">{{ report.ai_summary }}</p>
    </UiCard>
    <UiCard v-if="report.fields?.length">
      <details>
        <summary>Извлечённые данные для сверки ({{ report.fields.length }})</summary>
        <div class="clauses" tabindex="0">
          <div v-for="(field, i) in report.fields" :key="i">
            <strong>{{ field.label }} · {{ field.value }}</strong>
            <p class="hint">{{ source(field) }}</p>
            <p class="text">{{ field.quote }}</p>
          </div>
        </div>
      </details>
    </UiCard>
    <UiCard v-if="report.clauses?.length">
      <details>
        <summary>Распознанные пункты и фрагменты ({{ report.clauses.length }})</summary>
        <div class="clauses" tabindex="0">
          <div v-for="(item, i) in report.clauses" :key="i">
            <strong>{{ source(item) }}</strong>
            <p class="text">{{ item.quote }}</p>
          </div>
        </div>
      </details>
    </UiCard>
    <UiCard v-for="(item, i) in report.findings" :key="i">
      <strong :class="{warning: item.level === 'warning'}">
        {{ item.level === 'warning' ? 'Предупреждение' : 'Для сверки' }} · {{ i + 1 }}
      </strong>
      <h3>{{ item.message }}</h3>
      <div class="quotes">
        <blockquote>
          <small>{{ source(item) }}</small>
          <p class="text">{{ item.quote || 'Цитата недоступна' }}</p>
        </blockquote>
        <blockquote v-if="item.reference">
          <small>Для сравнения · {{ source(item.reference) }}</small>
          <p class="text">{{ item.reference.quote }}</p>
        </blockquote>
      </div>
      <p v-if="item.suggestion">{{ item.suggestion }}</p>
    </UiCard>
  </section>
</template>

<style scoped>
.report { display:grid; gap:14px; margin-top:28px }
header, .quotes { display:flex; align-items:center; gap:10px; flex-wrap:wrap }
h2 { margin-right:auto }
span { display:block; margin-top:6px }
.card { padding:18px }
summary, strong { color:var(--accent); font-size:14px }
.warning { color:#784206 }
h3 { font-size:16px; margin-top:4px }
.text { white-space:pre-wrap; margin-top:6px }
.quotes { align-items:stretch; margin:14px 0 }
blockquote { margin:0; padding:14px; flex:1 1 270px; background:var(--bg); border-left:3px solid var(--accent) }
.clauses { max-height:50vh; overflow:auto }
.clauses > div { margin-top:16px }
</style>
