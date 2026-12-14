// Общий HTTP-клиент, сессия, разбор потока SSE и передача документа.
const TOKEN_KEY = 'aitest2_token'
const NAME_KEY = 'aitest2_username'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}
export function getUsername() {
  return localStorage.getItem(NAME_KEY) || ''
}
export function setAuth(token, username) {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(NAME_KEY, username)
}
export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(NAME_KEY)
}

// Привязываем ответ к исходному входу. Запоздалый 401 не закрывает новую сессию.
async function request(path, options) {
  const token = getToken()
  const res = await fetch('/api' + path, {
    ...options,
    headers: {...options.headers, ...(token ? { Authorization: 'Bearer ' + token } : {})},
  })
  if (getToken() !== token) throw new Error('Сессия изменилась')
  if (res.ok) return res
  if (res.status === 401 && token) {
    clearAuth()
    location.hash = '#/login'
  }
  const problem = await res.json().catch(() => ({}))
  const message = problem.error || problem.detail
  const error = new Error(typeof message === 'string' ? message :
    res.status === 422 ? 'Проверьте значения полей' : 'Ошибка сервера ' + res.status)
  error.status = res.status
  throw error
}

export async function api(path, { method = 'GET', body, signal } = {}) {
  const res = await request(path, {
    method, signal, headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return res.json()
}

// Только одновременно начатые запросы делят один ответ. Роль не хранится в браузере.
let pending
export function getSession() {
  const token = getToken()
  if (pending?.token === token) return pending.promise
  const promise = api('/auth/me').finally(() => {
    if (pending?.promise === promise) pending = undefined
  })
  pending = { token, promise }
  return promise
}

export function documentKind(file) {
  const kind = file.name.split('.').pop().toLowerCase()
  if (!['pdf','docx','jpg','jpeg','png'].includes(kind)) throw Error('Выберите PDF, DOCX, PNG или JPEG')
  return kind
}

async function uploadDocument(url, file, signal) {
  const res = await request(url, {
    method:'POST', signal, body:file, headers:{'Content-Type':'application/octet-stream'},
  })
  return res.json()
}

export async function recognizeDocument(file, force, signal) {
  const url = '/ocr/' + documentKind(file) + '?force=' + (force ? 1 : 0) + '&preview=1'
  return uploadDocument(url, file, signal)
}

export function queueDocument(file, signal) {
  return uploadDocument('/v1/ocr/jobs?kind=' + documentKind(file), file, signal)
}

// SSE поверх POST. Читаем блоки по границам событий, сохраняя значимые пробелы.
export async function streamChat(dialogId, content, { signal, think, onStart, onStatus, onThink, onDelta, onDone, onError }) {
  const res = await request(`/dialogs/${dialogId}/messages`, {
    method:'POST', signal, headers:{'Content-Type':'application/json'},
    body:JSON.stringify({content,think}),
  })
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let separator
    while ((separator = /\r?\n\r?\n/.exec(buffer))) {
      const block = buffer.slice(0, separator.index)
      buffer = buffer.slice(separator.index + separator[0].length)
      let event = 'message'
      const dataLines = []
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''))
      }
      const data = dataLines.join('\n')
      if (event === 'start') onStart?.(JSON.parse(data))
      else if (event === 'status') onStatus?.(data)
      else if (event === 'think') onThink?.(data)
      else if (event === 'delta') onDelta?.(data)
      else if (event === 'done') onDone?.(JSON.parse(data))
      else if (event === 'error') onError?.(data)
    }
  }
}
