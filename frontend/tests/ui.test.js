// Проверки доступности общих компонентов и поведения элементов внутри форм.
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
const { UiButton, UiCard, UiAlert, UiInput, UiSelect } = await server.ssrLoadModule('/src/shared/ui/index.js')

test('Обычная кнопка не отправляет форму, кнопка загрузки блокирует повторную отправку', async () => {
  const ordinary = await renderToString(h(UiButton, null, () => 'Назад'))
  assert.match(ordinary, /type="button"/)
  assert.doesNotMatch(ordinary, /disabled/)
  const locked = await renderToString(h(UiButton, { disabled: true, 'aria-label': 'Удалить диалог' }))
  assert.match(locked, /disabled/)
  assert.match(locked, /aria-label="Удалить диалог"/)
  const busy = await renderToString(h(UiButton, { type: 'submit', loading: true }, () => 'Сохраняю…'))
  assert.match(busy, /type="submit"/)
  assert.match(busy, /disabled/)
  assert.match(busy, /aria-busy="true"/)
  assert.match(busy, /Сохраняю…/)
})

test('У ошибки роль alert, у остальных уведомлений status', async () => {
  for (const type of ['error', 'success', 'warning', 'info']) {
    const html = await renderToString(h(UiAlert, { type }, () => 'Сообщение'))
    assert.match(html, type === 'error' ? /role="alert"/ : /role="status"/)
    assert.match(html, /Сообщение/)
  }
})

test('Карточка формы сохраняет заголовок, подписи и ограничения полей', async () => {
  const form = await renderToString(h(UiCard, { as: 'form', title: 'Настройки' }, () => [
    h(UiInput, { label: 'Температура', type: 'number', min: 0, modelValue: 0 }),
    h(UiSelect, { label: 'Модель', required: true }, () => h('option', 'Локальная')),
  ]))
  assert.match(form, /<form\b/)
  assert.match(form, /<h2[^>]*>Настройки<\/h2>/)
  assert.match(form, /<label[^>]*>Температура\s*<input[^>]*min="0"[^>]*>/)
  assert.match(form, /<input[^>]*value="0"/)
  assert.match(form, /<label[^>]*>Модель\s*<select[^>]*required[^>]*>.*Локальная/)
})

test('Загрузка показывает подпись и фильтр файлов, флажок отражает состояние', async () => {
  const ui = await server.ssrLoadModule('/src/shared/ui/index.js')
  assert.ok(ui.UiFileUpload && ui.UiCheckbox)
  const picker = await renderToString(h(ui.UiFileUpload, { accept: '.pdf', label: 'Документ', disabled:true }))
  assert.match(picker, /aria-label="Документ"/)
  assert.match(picker, /accept=".pdf"/)
  assert.match(picker, /disabled/)
  const flag = await renderToString(h(ui.UiCheckbox, { label:'Обновить', modelValue:true }))
  assert.match(flag, /checked/)
  assert.match(flag, /Обновить/)
})
