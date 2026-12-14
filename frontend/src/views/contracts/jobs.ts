// Последовательная отправка не занимает очередь OCR сразу всем комплектом.
import { api, documentKind, getToken, queueDocument } from '../../api.js'

export const roles = {
  candidate: 'Проверяемый договор',
  base: 'Основной договор',
  previous: 'Предыдущая версия',
  template: 'Типовой договор',
  supplement: 'Дополнительное соглашение',
}
type Source = { role: keyof typeof roles, file: File }

export interface Fragment {
  role: keyof typeof roles
  document: string
  page: number | null
  clause: string
  quote: string
}

export interface Report {
  summary: string
  ai_summary: string | null
  model?: string | null
  warnings: string[]
  markdown: string
  clauses?: Fragment[]
  fields?: (Fragment & { label: string, value: string })[]
  findings: (Fragment & {
    level: 'review' | 'warning'
    message: string
    suggestion: string
    reference?: Fragment | null
  })[]
}

function pause(signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted()
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', stop)
      resolve()
    }, 1000)
    function stop() {
      clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', stop, { once: true })
  })
}

function checkSession(token: string, signal: AbortSignal) {
  signal.throwIfAborted()
  if (!token || getToken() !== token) throw new Error('Сессия изменилась')
}

const jobPath = (id: string) => '/v1/jobs/' + encodeURIComponent(id)

export async function checkContracts(
  files: Source[], useLlm: boolean, signal: AbortSignal,
  remember: (id: string) => void, progress: (text: string) => void,
): Promise<Report> {
  const token = getToken()
  async function wait(id: string, title: string) {
    remember(id)
    while (true) {
      checkSession(token, signal)
      const job = await api(jobPath(id), { signal })
      if (job.status === 'succeeded') return
      if (job.status === 'failed') throw new Error(title + ' · ' + (job.error || 'Ошибка обработки'))
      if (!['queued', 'running'].includes(job.status)) throw new Error('Неизвестный статус задания')
      progress(title + ' · ' + (job.status === 'queued' ? 'В очереди' : job.stage))
      await pause(signal)
    }
  }

  for (const { file } of files) {
    documentKind(file)
    if (file.size > 20 * 1024 * 1024) throw new Error(file.name + ' превышает 20 МиБ.')
  }
  const documents = []
  for (const { role, file } of files) {
    checkSession(token, signal)
    const title = `Распознавание ${documents.length + 1} из ${files.length} · ${file.name}`
    progress(title)
    const { id } = await queueDocument(file, signal)
    await wait(id, title)
    documents.push({ job_id: id, role, name: file.name })
  }
  checkSession(token, signal)
  progress('Проверка договора')
  const { id } = await api('/v1/contracts/jobs', {
    method: 'POST', signal, body: { documents, use_llm: useLlm },
  })
  await wait(id, 'Проверка договора')
  checkSession(token, signal)
  return api(jobPath(id) + '/result', { signal })
}

// Отчёты создаются последними. Удаляем их до исходных распознаваний.
export async function deleteJobs(ids: Set<string>, signal: AbortSignal) {
  const token = getToken()
  let failure
  for (const id of [...ids].reverse()) {
    checkSession(token, signal)
    try {
      await api(jobPath(id), { method: 'DELETE', signal })
    } catch (error) {
      const status = (error as { status?: number }).status
      if (status === 409) {
        failure = error
        continue
      }
      if (status !== 404) throw error
    }
    ids.delete(id)
  }
  if (failure) throw failure
}
