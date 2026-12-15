// Пустая форма OCR доступна до ответа сервера. Некорректный результат не попадает в разметку.
import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'

const server = await createServer({
  server: { middlewareMode: true, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
after(() => server.close())

test('Страница распознавания сразу показывает форму без запроса к OCR', async () => {
  const { default: Screen } = await server.ssrLoadModule('/src/views/ocr/OcrScreen.vue')
  const html = await renderToString(h(Screen))
  assert.match(html, /Распознавание документов/)
  assert.match(html, /<input[^>]*type="file"[^>]*accept="\.pdf,\.docx,\.png,\.jpg,\.jpeg"/)
  assert.match(html.replace(/<!--.*?-->/g, ""), /<button[^>]*disabled[^>]*>Извлечь текст/)
})

const native = { page: 1, method: 'text', text: 'Срок', review: false }
const result = page => ({ pages: [page], markdown: 'Срок' })

test('Сверка сохраняет текстовый слой, скан и DOCX без номера страницы', async () => {
  const { readRecognition } = await server.ssrLoadModule('/src/views/ocr/response.ts')
  const data = {
    pages: [
      native,
      { ...native, page: null, method: 'docx', review: true },
      { ...native, page: 2, method: 'ocr', preview: 'data:image/jpeg;base64,AAAA',
        words: [{ line: 1, text: 'Срок', confidence: 95, bbox: [0, 0, 10, 12], review: false }],
        raster_size: [800, 900], review_reasons: ['Сверить'], table: { rows: [['Срок']], irregular: false } },
    ],
    markdown: 'Срок',
  }
  assert.equal(readRecognition(data), data)
})

test('Ошибка структуры обнаруживается до отображения и не раскрывает ответ сервера', async () => {
  const { readRecognition } = await server.ssrLoadModule('/src/views/ocr/response.ts')
  assert.throws(() => readRecognition({ pages: [], markdown: '' }), /нет страниц/)
  for (const data of [
    null, result(null), result({ ...native, review_reasons: 'Секрет' }),
    result({ ...native, words: [null] }), result({ ...native, words: [{ confidence: '95' }] }),
    result({ ...native, table: { rows: null } }), result({ ...native, preview: 'https://example.com/image' }),
    { pages: [native, null], markdown: 'Секрет' },
  ]) assert.throws(() => readRecognition(data), /^Error: Некорректный ответ OCR\./)
})
