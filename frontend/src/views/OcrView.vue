<!-- Загрузка документа, сверка слов с оригиналом и экспорт Markdown и JSON. -->
<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef } from 'vue'
import { recognizeDocument } from '../api'

interface Word {
  line: number
  text: string
  review: boolean
  confidence: number
  bbox: [number, number, number, number]
}

interface Page {
  page: number | null
  method: 'docx' | 'ocr' | 'text'
  text: string
  review: boolean
  review_reasons?: string[]
  words?: Word[]
  preview?: string | null
  raster_size?: [number, number]
  rotation?: number
  native_text?: string
  ocr_text?: string
  table?: { rows: string[][], irregular: boolean }
}

interface Recognition {
  pages: Page[]
  markdown: string
}

const sources = { docx: 'Документ DOCX', ocr: 'Распознавание OCR', text: 'Текстовый слой PDF' }
const file = shallowRef<File | null>(null)
const kind = computed(() => file.value?.name.split('.').pop()?.toLowerCase())
const force = ref(false)
const busy = ref(false)
const error = ref('')

// Ответ хранится целиком. Выбор слова и фильтр страниц меняют только представление.
const result = shallowRef<Recognition | null>(null)
const reviewOnly = ref(false)
const fullText = ref(false)
const page = shallowRef<Page | null>(null)
const selected = shallowRef<Word | null>(null)
const allPages = computed(() => result.value?.pages ?? [])
const reviewPages = computed(() => allPages.value.filter(p => p.review))
const pages = computed(() => reviewOnly.value ? reviewPages.value : allPages.value)
const index = computed(() => page.value ? pages.value.indexOf(page.value) : -1)

const lines = computed(() => {
  const rows: Word[][] = []
  for (const word of page.value?.words ?? []) {
    const last = rows[rows.length - 1]
    if (!last || last[0].line !== word.line) rows.push([word])
    else last.push(word)
  }
  return rows
})

// Сервер возвращает координаты на повёрнутом растре. Доли от его размера
// сохраняют положение рамки при любом масштабе миниатюры.
const box = computed(() => {
  if (!selected.value?.bbox || !page.value?.raster_size) return null
  const [x, y, w, h] = selected.value.bbox
  const [width, height] = page.value.raster_size
  return {
    left: x / width * 100 + '%', top: y / height * 100 + '%',
    width: w / width * 100 + '%', height: h / height * 100 + '%'
  }
})

function go(next: Page | null) {
  selected.value = null
  page.value = next
}

function filter(checked: boolean) {
  reviewOnly.value = checked
  if (index.value < 0) go(pages.value[0] ?? null)
}

function pick(event: Event) {
  const input = event.target as HTMLInputElement
  const next = input.files?.[0]
  if (!next || busy.value) return
  file.value = next
  force.value = false
  result.value = null
  go(null)
  error.value = ''
}

// При переключении разделов KeepAlive сохраняет запрос. Выход из учётной
// записи удаляет компонент, после чего ответ уже не должен попасть в интерфейс.
let request: AbortController | undefined
onUnmounted(() => request?.abort())

async function run() {
  if (!file.value || busy.value) return
  error.value = ''
  if (file.value.size > 20 * 1024 * 1024) {
    error.value = 'Файл превышает 20 МиБ.'
    return
  }
  if (!file.value.size || !/\.(pdf|docx|png|jpe?g)$/i.test(file.value.name)) {
    error.value = 'Выберите непустой файл PDF, DOCX, PNG или JPEG.'
    return
  }
  busy.value = true
  result.value = null
  go(null)
  request = new AbortController()
  const { signal } = request
  try {
    const data: Recognition = await recognizeDocument(file.value, force.value, signal)
    if (signal.aborted) return
    if (!data?.pages?.length) throw Error('В документе нет страниц.')
    result.value = data
    fullText.value = false
    reviewOnly.value = false
    go(reviewPages.value[0] ?? data.pages[0])
  } catch (e) {
    if (signal.aborted) return
    error.value = e instanceof TypeError || e instanceof SyntaxError
      ? 'Нет ответа от сервиса распознавания. Проверьте подключение и повторите попытку.'
      : e instanceof Error ? e.message : 'Не удалось обработать документ.'
  } finally {
    request = undefined
    busy.value = false
  }
}

function save(ext: 'md' | 'json') {
  const data = result.value
  if (!data || !file.value) return
  // Исключаем тяжёлые миниатюры, сохраняя все страницы и служебные поля OCR.
  const content = ext === 'md' ? data.markdown : JSON.stringify({
    ...data, pages: data.pages.map(({ preview, ...rest }) => rest)
  }, null, 2)
  const type = ext === 'md' ? 'text/markdown;charset=utf-8' : 'application/json'
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([content], { type }))
  link.download = file.value.name + '.' + ext
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
</script>

<template>
  <main class="page" :class="{start: !result}">
    <div class="page-head">
      <h1>Распознавание документов</h1>
      <p v-if="!result" class="hint">Извлеките текст, сверьте его с оригиналом и скачайте в Markdown или JSON.</p>
    </div>
    <section class="card upload" aria-label="Загрузка документа" :aria-busy="busy">
      <div v-if="!result" class="row heading">
        <h2>Загрузите документ</h2>
        <span class="local">Локальная обработка</span>
      </div>
      <div class="row">
        <label class="picker">
          <input type="file" aria-label="Выбрать файл" accept=".pdf,.docx,.png,.jpg,.jpeg" :disabled="busy" @change="pick">
          <svg v-if="!result" aria-hidden="true" width="48" height="48" viewBox="0 0 48 48" fill="none">
            <rect width="48" height="48" rx="14" fill="var(--soft)"/>
            <path d="M24 29V13m-7 7 7-7 7 7M12 27v5a3 3 0 0 0 3 3h18a3 3 0 0 0 3-3v-5"
              stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <strong>{{ file ? file.name : 'Выберите файл или перетащите его сюда' }}</strong>
          <span>{{ file ? 'Выбрать другой файл' : 'PDF, DOCX, PNG или JPEG · до 20 МиБ · PDF до 60 страниц' }}</span>
        </label>
        <label class="force" v-if="kind==='pdf'">
          <input type="checkbox" v-model="force" :disabled="busy">
          Распознать все страницы заново, включая страницы с текстовым слоем
        </label>
        <button class="primary" :disabled="!file || busy" @click="run">
          {{ busy ? 'Обработка…' : 'Извлечь текст' }}
        </button>
      </div>
      <p v-if="error" class="banner error" role="alert">{{ error }}</p>
      <span role="status" class="sr">{{ busy ? 'Идёт обработка документа.' : result ? 'Обработка завершена.' : '' }}</span>
    </section>

    <section v-if="result && page" aria-label="Результат">
      <div class="row toolbar">
        <div class="switch">
          <button :aria-pressed="!fullText" @click="fullText=false">Сверка</button>
          <button :aria-pressed="fullText" @click="fullText=true">Весь текст</button>
        </div>
        <button @click="save('md')">Скачать Markdown</button>
        <button @click="save('json')">Скачать JSON</button>
      </div>
      <pre tabindex="0" v-if="fullText" class="card">{{ result.markdown }}</pre>
      <div v-else class="card">
        <nav class="row" v-if="page.page" aria-label="Страницы">
          <button aria-label="Предыдущая страница" :disabled="index<=0" @click="go(pages[index-1])">←</button>
          <select aria-label="Страница" :value="index" @change="go(pages[($event.target as HTMLSelectElement).selectedIndex])">
            <option v-for="(p,i) in pages" :key="p.page" :value="i">
              Стр. {{ p.page }} из {{ result.pages.length }}{{ p.review ? ' · Сверить' : '' }}
            </option>
          </select>
          <button aria-label="Следующая страница" :disabled="index>=pages.length-1" @click="go(pages[index+1])">→</button>
          <label v-if="reviewPages.length">
            <input type="checkbox" :checked="reviewOnly" @change="filter(($event.target as HTMLInputElement).checked)">
            Только для сверки ({{ reviewPages.length }})
          </label>
        </nav>
        <article :key="page.page">
          <div class="notice" v-if="page.review">
            <strong>Сверьте с оригиналом.</strong> {{ page.review_reasons?.join(' · ') }}
          </div>
          <div class="work" :class="{split: page.preview}">
            <aside v-if="page.preview" aria-label="Миниатюра документа">
              <div class="sheet">
                <img :src="page.preview" :alt="'Миниатюра страницы ' + page.page">
                <span v-if="box" class="box" :style="box"></span>
              </div>
            </aside>
            <div class="text">
              <h2>{{ sources[page.method] || page.method }} <small v-if="page.rotation">Поворот на {{ page.rotation }}° по часовой стрелке</small></h2>
              <template v-if="lines.length">
                <p class="hint"><span class="weak">Низкая уверенность</span> · <span class="number">Цифры</span></p>
                <p class="hint" role="status">
                  <template v-if="selected">«{{ selected.text }}» · оценка OCR {{ selected.confidence.toFixed(1) }} из 100</template>
                  <template v-else>{{ page.preview ? 'Нажмите на слово, чтобы найти его на миниатюре.' : 'Нажмите на слово, чтобы узнать оценку OCR.' }}</template>
                </p>
                <div class="words">
                  <div v-for="(line,i) in lines" :key="i">
                    <template v-for="(word,j) in line" :key="j">
                      <button class="word" :class="{weak: word.review, number: /[0-9]/.test(word.text)}"
                        :aria-pressed="selected===word" :title="(word.review ? 'Сверить · ' : '') + 'OCR ' + word.confidence.toFixed(1)"
                        @click="selected=word">{{ word.text }}</button>{{ ' ' }}
                    </template>
                  </div>
                </div>
              </template>
              <pre v-else>{{ page.text || 'Текст не извлечён.' }}</pre>
              <details v-if="page.native_text">
                <summary>Исходный текстовый слой PDF</summary>
                <pre tabindex="0">{{ page.native_text }}</pre>
              </details>
              <details v-if="page.ocr_text != null">
                <summary>Альтернативное распознавание страницы</summary>
                <pre tabindex="0">{{ page.ocr_text || 'Текст не извлечён.' }}</pre>
              </details>
              <details v-if="page.table">
                <summary>Таблица · черновик для сверки</summary>
                <p class="notice" v-if="page.table.irregular">Проверьте объединения ячеек по оригиналу.</p>
                <div class="table-scroll" tabindex="0" role="region" aria-label="Черновик таблицы">
                  <table>
                    <tbody>
                      <tr v-for="(row,i) in page.table.rows" :key="i">
                        <td v-for="(cell,j) in row" :key="j">{{ cell }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </details>
            </div>
          </div>
        </article>
      </div>
    </section>
  </main>
</template>

<style scoped>
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px }
h2, pre { margin: 0 }
h2 { font-size: 18px }
.heading { margin-bottom: 20px }
.local { color: var(--accent); margin-left: auto; font-size: 13px }
.local::before { content: '●'; margin-right: 7px }
.picker:focus-within { outline: 3px solid var(--accent); outline-offset: 3px }
.primary { padding: 12px 20px }
.picker svg { display: block; margin: 0 auto 15px }
.banner { margin: 16px 0 0; overflow-wrap: anywhere }
input[type=checkbox] { width: 17px; height: 17px; accent-color: var(--accent); vertical-align: middle; margin: 0 5px 2px 0 }
label, summary { cursor: pointer; font-size: 14px }
.upload { padding: 16px 20px }
.picker { flex: 1 1 230px; position: relative; overflow-wrap: anywhere }
.picker input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: pointer }
.picker span { display: block; color: var(--accent); font-size: 13px }
.force { flex: 1 1 320px }
main.start { max-width: 740px; padding-top: clamp(32px, 8vh, 90px) }
.start .upload { padding: clamp(18px, 4vw, 36px) }
.start .row:not(.heading) { gap: 20px }
.start .upload > .row:not(.heading) > * { flex: 1 1 100% }
.start .picker { padding: 52px 14px; text-align: center; border: 1.5px dashed #82a2df; border-radius: var(--radius); background: #f6f9ff }
.start .picker:hover { background: #ecf1fa }
.start strong { font-size: 16px; color: var(--accent) }
.start .picker span { color: #5a5a5a; margin-top: 6px }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%) }
.toolbar { margin: 20px 0 14px }
.switch { display: flex; margin-right: auto; padding: 3px; border-radius: 10px; background: #ebedf3 }
.switch button { border: none; background: transparent }
.switch [aria-pressed=true] { background: white; color: var(--accent); box-shadow: 0 1px 3px #18373524 }
nav { padding: 14px 20px; border-bottom: 1px solid var(--line) }
nav label { margin-left: auto }
nav button { font-size: 18px; padding: 5px 12px }
nav select { max-width: 100%; min-width: 0; flex-shrink: 1 }
.notice { padding: 12px 20px; background: #fff5dc; color: #70450a; font-size: 14px }
.work { display: grid; grid-template-columns: minmax(0,1fr) }
.split { grid-template-columns: repeat(2, minmax(0,1fr)) }
aside { padding: 16px; background: #ebedf3; text-align: center; border-radius: 0 0 0 14px }
.sheet { position: relative; display: inline-block; vertical-align: top; max-width: 100%; box-shadow: 0 2px 7px #12282922 }
.sheet img { display: block; max-width: 100%; max-height: 60vh }
.box { position: absolute; outline: 2px solid #0b50cc; background: #4789ff33 }
.text, pre.card { padding: 22px; overflow-wrap: anywhere }
.hint, small { color: var(--muted); margin: 8px 0; font-size: 14px; font-weight: 400 }
.words, pre { font: inherit; font-size: 16px; line-height: 1.8; max-height: 54vh; overflow: auto; margin-top: 16px }
pre { white-space: pre-wrap; overflow-wrap: anywhere }
.word { display: inline; min-height: auto; background: transparent; font: inherit; color: inherit; padding: 0 1px; border: none; border-radius: 3px; max-width: 100%; overflow-wrap: anywhere }
.word:hover { background: var(--soft) }
.number { color: #14528b; text-decoration: underline; text-underline-offset: 3px }
.weak, .word.weak { color: #793b02; background: #ffe0a6; font-weight: 650 }
.word[aria-pressed=true], .word[aria-pressed=true]:hover { color: white; background: #164c9f }
.word:focus-visible { outline-offset: -2px }
details { margin-top: 16px; color: var(--accent) }
details pre { color: var(--ink) }
.table-scroll { overflow: auto; max-height: 45vh; margin-top: 12px }
table { border-collapse: collapse; width: 100%; color: var(--ink); font-size: 14px }
td { padding: 6px 10px; white-space: pre-wrap; min-width: 6em; border: 1px solid #d6dce6; vertical-align: top }
tr:nth-child(even) { background: var(--bg) }
@media (max-width: 760px) {
  .local { margin-left: 0 }
  .split { grid-template-columns: minmax(0, 1fr) }
  aside { padding: 8px; border-radius: 0 }
  .sheet img { max-height: 30vh }
  .text, pre.card, nav, .upload { padding: 12px }
  .words { max-height: 34vh }
  .toolbar { gap: 6px }
  nav label { margin-left: 0 }
  button, select { padding: 9px; font-size: 13px }
}
@media (max-width: 520px) {
  .switch { width: 100% }
  .toolbar button { flex-grow: 1 }
}
</style>
