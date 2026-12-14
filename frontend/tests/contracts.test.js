// Проверка очереди договоров на границе HTTP и доступности формы и отчёта.
import assert from 'node:assert/strict'
import { after, beforeEach, test } from 'node:test'
import { createServer } from 'vite'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'

const server = await createServer({
  server: { middlewareMode: true, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
after(() => server.close())
const loadJobs = () => server.ssrLoadModule('/src/views/contracts/jobs.ts')
const file = name => new File(['текст'], name)
const candidate = { role: 'candidate', file: file('Проект.PDF') }
const report = {
  summary: 'Есть изменение', ai_summary: null, warnings: ['Сверьте сумму'], markdown: '# Сроки',
  findings: [{
    document: 'Проект.PDF', page: 1, clause: '2.1', quote: 'Поставка <b>завтра</b>',
    kind: 'change', level: 'review', message: 'Изменён срок', suggestion: 'Уточните дату',
    reference: { document: 'Договор.docx', role: 'base', page: null, clause: '1', quote: 'Поставка сегодня' },
  }],
}
let controller, token
beforeEach(() => {
  controller = new AbortController()
  token = 'active'
  globalThis.localStorage = { getItem: () => token }
})

test('Каждый файл распознан до сверки, роли и имена сохранены, отчёт получен после завершения', async () => {
  const { checkContracts } = await loadJobs()
  const sources = [
    candidate, { role: 'base', file: file('Договор.docx') },
    { role: 'previous', file: file('старая.jpeg') }, { role: 'template', file: file('образец.png') },
    { role: 'supplement', file: file('ДС.jpg') }, { role: 'supplement', file: file('ДС2.pdf') },
  ]
  const pending = ['pdf', 'docx', 'jpeg', 'png', 'jpg', 'pdf']
  const jobs = [], progress = []
  let current = null, queued = true
  globalThis.fetch = async (url, options) => {
    assert.equal(options.headers.Authorization, 'Bearer active')
    assert.equal(options.signal, controller.signal)
    if (options.method === 'POST') {
      assert.equal(current, null)
      if (pending.length) {
        assert.equal(url, '/api/v1/ocr/jobs?kind=' + pending.shift())
        assert.equal(options.headers['Content-Type'], 'application/octet-stream')
        assert.equal(options.body, sources[jobs.length].file)
      } else {
        assert.equal(url, '/api/v1/contracts/jobs')
        assert.deepEqual(JSON.parse(options.body), {
          use_llm: false,
          documents: sources.map(({ role, file }, i) => ({ job_id: String(i + 1), role, name: file.name })),
        })
      }
      current = String(jobs.length + 1)
      return Response.json({ id: current, status: 'queued' }, { status: 202 })
    }
    if (current) {
      assert.equal(url, '/api/v1/jobs/' + current)
      if (queued) {
        queued = false
        return Response.json({ id: current, status: 'running', stage: 'Чтение страниц', error: null })
      }
      const id = current
      current = null
      return Response.json({ id, status: 'succeeded', stage: 'Готово', error: null })
    }
    assert.equal(url, '/api/v1/jobs/7/result')
    return Response.json(report)
  }
  const result = await checkContracts(sources, false, controller.signal, id => jobs.push(id), s => progress.push(s))
  assert.deepEqual(result, report)
  assert.deepEqual(jobs, ['1', '2', '3', '4', '5', '6', '7'])
  assert.ok(progress.some(s => s.includes('Чтение страниц')))
})

test('Недопустимый формат в конце списка останавливает загрузку всего комплекта', async () => {
  const { checkContracts } = await loadJobs()
  globalThis.fetch = () => assert.fail('Файлы не должны отправляться')
  await assert.rejects(checkContracts([candidate, { role: 'base', file: file('Текст.doc') }],
    false, controller.signal, () => {}, () => {}), /PDF/)
})

test('Ошибка OCR сохраняет ID для удаления и исключает запуск анализа', async () => {
  const { checkContracts } = await loadJobs()
  const ids = []
  globalThis.fetch = async url => {
    if (url === '/api/v1/ocr/jobs?kind=pdf') return Response.json({ id: 'a', status: 'queued' }, { status: 202 })
    assert.equal(url, '/api/v1/jobs/a')
    return Response.json({ id: 'a', status: 'failed', stage: 'Ошибка', error: 'Ошибка документа' })
  }
  await assert.rejects(checkContracts([candidate], true, controller.signal, id => ids.push(id), () => {}), /Ошибка документа/)
  assert.deepEqual(ids, ['a'])
})

test('Выход во время ожидания завершает опрос', async () => {
  const { checkContracts } = await loadJobs()
  globalThis.fetch = async url => {
    if (url === '/api/v1/ocr/jobs?kind=pdf') return Response.json({ id: 'a', status: 'queued' }, { status: 202 })
    assert.equal(url, '/api/v1/jobs/a')
    setTimeout(() => controller.abort(), 5)
    return Response.json({ id: 'a', status: 'queued', stage: 'В очереди', error: null })
  }
  await assert.rejects(checkContracts([candidate], false, controller.signal, () => {}, () => {}), { name: 'AbortError' })
})

test('При удалении занятые задания остаются для повтора, уже отсутствующие исключаются', async () => {
  const { deleteJobs } = await loadJobs()
  const remaining = new Set(['busy', 'gone', 'ready'])
  globalThis.fetch = async (url, options) => {
    assert.equal(options.method, 'DELETE')
    if (url === '/api/v1/jobs/busy') return Response.json({ error: 'Занято' }, { status: 409 })
    if (url === '/api/v1/jobs/gone') return Response.json({ error: 'Нет' }, { status: 404 })
    assert.equal(url, '/api/v1/jobs/ready')
    return Response.json({ ok: true })
  }
  await assert.rejects(deleteJobs(remaining, controller.signal), /Занято/)
  assert.deepEqual([...remaining], ['busy'])
})

test('В форме есть пять ролей, несколько ДС, Qwen выключен, отправка без договора недоступна', async () => {
  const { default: View } = await server.ssrLoadModule('/src/views/ContractsView.vue')
  const html = await renderToString(h(View))
  assert.equal(html.match(/type="file"/g)?.length, 5)
  assert.match(html, /<input[^>]*multiple/)
  assert.match(html, /Qwen/)
  assert.doesNotMatch(html, /<input[^>]*checked/)
  assert.match(html, /<button[^>]*type="submit"[^>]*disabled/)
})

test('Отчёт показывает обе цитаты как текст, сообщение, совет и предупреждения', async () => {
  const { default: Report } = await server.ssrLoadModule('/src/views/contracts/ContractReport.vue')
  const html = await renderToString(h(Report, { report }))
  for (const text of ['Поставка &lt;b&gt;завтра&lt;/b&gt;', 'Поставка сегодня', 'Сверьте сумму',
    'Договор.docx', 'Изменён срок', 'Уточните дату', 'Скачать JSON', 'Скачать Markdown']) {
    assert.ok(html.includes(text), text)
  }
})

test('Смена пользователя между распознаванием и сверкой не отправляет документы новому владельцу', async () => {
  const { checkContracts } = await loadJobs()
  globalThis.fetch = async url => {
    if (url === '/api/v1/ocr/jobs?kind=pdf') return Response.json({ id: 'a', status: 'queued' }, { status: 202 })
    assert.fail('Не должно быть запроса с чужим токеном')
  }
  await assert.rejects(checkContracts([candidate], false, controller.signal, () => { token = 'changed' }, () => {}), /Сессия/)
})

test('Показывает распознанные пункты и текст Qwen даже при отсутствии замечаний', async () => {
  const { default: Report } = await server.ssrLoadModule('/src/views/contracts/ContractReport.vue')
  const html = await renderToString(h(Report, { report: {
    ...report, findings: [], ai_summary: 'Черновик от модели',
    fields: [{ document: 'Проект.PDF', role: 'candidate', page: 1, clause: '2', label: 'Сумма', value: '900 руб.' }],
    clauses: [{ document: 'Проект.PDF', role: 'candidate', page: 1, clause: '2', quote: 'Поставка на склад' }],
  } }))
  assert.match(html, /Поставка на склад/)
  assert.match(html, /Черновик от модели/)
  assert.match(html, /900 руб\./)
})
