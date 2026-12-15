// Проверка полей, к которым обращается экран сверки. Ошибки не раскрывают содержимое документа.
export interface Word {
  line: number
  text: string
  review: boolean
  confidence: number
  bbox: [number, number, number, number]
}

export interface Page {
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

export interface Recognition {
  pages: Page[]
  markdown: string
}

function numericTuple(value: unknown, length: number) {
  return Array.isArray(value) && value.length === length && value.every(Number.isFinite)
}

function validPage(page: Page) {
  return page != null && typeof page.text === 'string'
    && (page.page === null || Number.isInteger(page.page))
    && ['text', 'ocr', 'docx'].includes(page.method)
    && (page.review_reasons == null || Array.isArray(page.review_reasons))
    && (page.preview == null || (typeof page.preview === 'string' && /^data:image\/(jpeg|png);base64,/.test(page.preview)))
    && (page.raster_size == null || (numericTuple(page.raster_size, 2) && page.raster_size.every(n => n > 0)))
    && (page.table == null || (Array.isArray(page.table.rows) && page.table.rows.every(Array.isArray)))
    && (page.words == null || (Array.isArray(page.words) && page.words.every(word =>
      word != null && typeof word.text === 'string' && Number.isFinite(word.confidence)
      && Number.isInteger(word.line) && numericTuple(word.bbox, 4))))
}

// Проверяем весь документ до записи в состояние, включая страницы, которые пользователь откроет позже.
export function readRecognition(value: unknown): Recognition {
  const data = value as Recognition
  if (!Array.isArray(data?.pages) || typeof data.markdown !== 'string' || !data.pages.every(validPage)) {
    throw Error('Некорректный ответ OCR. Проверьте версии интерфейса и сервера, затем повторите попытку.')
  }
  if (!data.pages.length) throw Error('В документе нет страниц.')
  return data
}
