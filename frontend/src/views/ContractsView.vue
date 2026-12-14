<!-- Выбранные файлы и номера заданий живут в экране до выхода из учётной записи. -->
<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { UiAlert, UiButton, UiCard, UiCheckbox, UiFileUpload } from '../shared/ui'
import { checkContracts, deleteJobs, roles, type Report } from './contracts/jobs'
import ContractReport from './contracts/ContractReport.vue'

const accept = '.pdf,.docx,.png,.jpg,.jpeg'
const comparisons = ['base', 'previous', 'template'] as const
const files = ref<Record<'candidate' | typeof comparisons[number], File | null>>({
  candidate: null, base: null, previous: null, template: null,
})
const supplements = ref<File[]>([])
const useLlm = ref(false)
const report = shallowRef<Report | null>(null)
const progress = ref('')
const error = ref('')
const busy = ref(false)
const ids = ref(new Set<string>())
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())

// Не показываем выводы по старому комплекту под новыми именами.
watch([files, supplements, useLlm], () => {
  report.value = null
  progress.value = error.value = ''
}, { deep: true })

function addSupplements(event: Event) {
  const input = event.target as HTMLInputElement
  supplements.value.push(...Array.from(input.files || []))
  input.value = ''
}

async function run() {
  const candidate = files.value.candidate
  if (busy.value || !candidate) return
  const sources = [
    { role: 'candidate' as const, file: candidate },
    ...comparisons.flatMap(role => {
      const file = files.value[role]
      return file ? [{ role, file }] : []
    }),
    ...supplements.value.map(file => ({ role: 'supplement' as const, file })),
  ]
  busy.value = true
  report.value = null
  progress.value = error.value = ''
  try {
    const data = await checkContracts(sources, useLlm.value, controller.signal,
      id => ids.value.add(id), text => { progress.value = text })
    if (!controller.signal.aborted) {
      report.value = data
      progress.value = 'Проверка завершена. Отчёт ниже.'
    }
  } catch (e) {
    showError(e)
  } finally {
    busy.value = false
  }
}

function showError(e: unknown) {
  if (controller.signal.aborted) return
  progress.value = ''
  error.value = e instanceof Error && !(e instanceof TypeError || e instanceof SyntaxError)
    ? e.message : 'Нет ответа от сервера. Проверьте подключение и повторите попытку.'
}

async function remove() {
  if (busy.value || !ids.value.size || !confirm('Удалить с сервера все задания и отчёты этой вкладки по договорам?')) return
  busy.value = true
  progress.value = 'Удаление заданий…'
  error.value = ''
  try {
    await deleteJobs(ids.value, controller.signal)
    report.value = null
    progress.value = 'Задания и отчёты удалены с сервера.'
  } catch (e) {
    showError(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="page">
    <header class="page-head">
      <h1>Проверка договоров</h1>
      <p class="hint">Загрузите договор для проверки. Для сверки условий добавьте связанные документы.</p>
    </header>
    <UiCard as="form" aria-label="Проверка договоров" @submit.prevent="run">
      <div class="documents">
        <section>
          <h2>{{ roles.candidate }}</h2>
          <UiFileUpload v-model="files.candidate" :label="roles.candidate" :accept="accept" :disabled="busy"
            hint="Выберите или перетащите файл" />
          <p class="hint">PDF, DOCX, PNG или JPEG · до 20 МиБ на файл</p>
        </section>
        <section>
          <h2>Для сравнения <small>необязательно</small></h2>
          <div class="row choice" v-for="role in comparisons" :key="role">
            <div>
              <small v-if="files[role]">{{ roles[role] }}</small>
              <UiFileUpload compact v-model="files[role]" :label="roles[role]" :accept="accept" :disabled="busy"
                hint="Выбрать файл" />
            </div>
            <UiButton v-if="files[role]" variant="secondary" :disabled="busy" @click="files[role] = null"
              :aria-label="'Убрать файл · ' + roles[role]">Убрать</UiButton>
          </div>
          <label class="choice multiple">
            Дополнительные соглашения
            <input type="file" multiple :accept="accept" :disabled="busy" @change="addSupplements">
            <span>Добавить файлы</span>
          </label>
          <div v-for="(file, i) in supplements" :key="i" class="row choice">
            <span>{{ file.name }}</span>
            <UiButton variant="secondary" :disabled="busy" @click="supplements.splice(i, 1)"
              :aria-label="'Убрать ' + file.name">Убрать</UiButton>
          </div>
        </section>
      </div>
      <div class="row actions">
        <UiCheckbox v-model="useLlm" :disabled="busy" label="Выделить главные замечания с помощью локальной модели (например, Qwen)" />
        <UiButton type="submit" :disabled="!files.candidate" :loading="busy">Проверить</UiButton>
      </div>
      <UiAlert v-if="error" type="error">{{ error }}</UiAlert>
      <UiAlert v-if="progress">{{ progress }}</UiAlert>
      <div class="row retention">
        <small>Сервер хранит задания и результаты до удаления. Удалите их здесь до выхода или перезагрузки страницы.</small>
        <UiButton v-if="ids.size" variant="danger" :disabled="busy" @click="remove">
          Удалить задания и отчёты ({{ ids.size }})
        </UiButton>
      </div>
    </UiCard>
    <ContractReport v-if="report" :report="report" />
  </main>
</template>

<style scoped>
.page { max-width:1080px; overflow-wrap:anywhere }
.page-head p, section p { margin-top:8px }
.card { padding:clamp(16px, 3vw, 28px) }
.documents { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:32px }
h2 { font-size:18px; margin-bottom:16px }
small { font-weight:normal; letter-spacing:normal }
.row { display:flex; align-items:center; justify-content:space-between; gap:12px }
.choice { padding:8px 0; font-size:14px }
.choice + .choice, .actions { border-top:1px solid var(--line) }
.choice > div { flex:1 }
.choice button { flex-shrink:0; padding:6px 10px }
.multiple { display:block; font-weight:bold; position:relative }
.multiple span { display:block; font-size:13px; font-weight:normal; color:var(--accent) }
.multiple input { position:absolute; inset:0; width:100%; height:100%; opacity:0; cursor:pointer }
.multiple:focus-within { outline:3px solid var(--accent) }
.actions, .retention { margin-top:18px; flex-wrap:wrap }
.actions { padding-top:18px }
.primary { padding:11px 32px }
.retention small { flex:1 1 320px }
.banner { margin-top:14px }
@media (max-width:720px) {
  .documents { grid-template-columns:1fr; gap:22px }
  .actions button, .retention button { width:100% }
}
</style>
