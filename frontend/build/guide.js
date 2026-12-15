// Собираем локальный справочник только из перечисленных файлов репозитория.
import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { basename } from 'node:path'
import { createRequire } from 'node:module'

const chapters = [
  ['overview', 'О проекте', 'README.md'],
  ['setup', 'Установка', 'docs/setup.md'],
  ['architecture', 'Архитектура', 'docs/architecture.md'],
  ['api', 'REST API', 'docs/api.md'],
  ['development', 'Модули и страницы', 'docs/development.md'],
  ['ui', 'Компоненты UI', 'docs/ui.md'],
  ['checks', 'Проверка работы', 'docs/checks.md'],
]

// На старом рабочем месте справка не должна блокировать запуск остальных разделов.
function renderer() {
  let MarkdownIt
  try {
    MarkdownIt = createRequire(import.meta.url)('markdown-it')
  } catch (error) {
    if (error.code !== 'MODULE_NOT_FOUND') throw error
    console.warn('Нет markdown-it или его зависимости. Справка открывается как текст.')
    return null
  }
  const md = new MarkdownIt({ html: false })
  const escape = md.utils.escapeHtml
  // В закрытом контуре пути из репозитория показываем как текст. Сетевые ресурсы не загружаем.
  md.renderer.rules.image = () => ''
  md.renderer.rules.link_open = (tokens, index) => {
    const path = tokens[index].attrGet('href').split('#')[0]
    const chapter = chapters.find(([, , file]) => basename(file) === basename(path))
    const end = tokens.slice(index + 1).find(token => token.type === 'link_close')
    if (chapter) return '<a href="#/guide/' + chapter[0] + '">'
    const label = tokens[index + 1]?.content
    if (end) end.meta = { path, repeat: label === path.replace(/^\.\.\//, '') }
    return '<span>'
  }
  md.renderer.rules.link_close = (tokens, index) => {
    const meta = tokens[index].meta
    if (meta?.repeat) return '</span>'
    return meta ? '</span> <code>' + escape(meta.path) + '</code>' : '</a>'
  }
  const fence = md.renderer.rules.fence
  md.renderer.rules.fence = (tokens, index, ...args) => {
    const block = fence(tokens, index, ...args)
    if (tokens[index].info.trim() !== 'mermaid') return block
    // Только собственные PNG. Изменённая схема не получает устаревшую иллюстрацию.
    const hash = createHash('sha256').update(tokens[index].content.trim()).digest('hex').slice(0, 12)
    const src = '/diagrams/diagram-' + hash + '.png'
    const image = existsSync(new URL('../public' + src, import.meta.url))
      ? `<a href="${src}" target="_blank" rel="noopener"><img src="${src}" alt="Открыть схему в полном размере" loading="lazy"></a>` : ''
    return image + '<details><summary>Исходный текст схемы Mermaid</summary>' + block + '</details>'
  }
  return md
}

const md = renderer()

export function renderGuide(source) {
  if (md) return md.render(source)
  const text = source.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
  return '<pre style="white-space:pre-wrap">' + text + '</pre>'
}

export function guidePlugin() {
  const name = 'virtual:project-guide'
  return {
    name: 'project-guide',
    resolveId(id) {
      if (id === name) return '\0' + name
    },
    load(id) {
      if (id !== '\0' + name) return
      const pages = chapters.map(([slug, title, file]) => {
        const path = fileURLToPath(new URL('../../' + file, import.meta.url))
        this.addWatchFile(path)
        const source = readFileSync(path, 'utf8')
        const [heading, ...lines] = source.split('\n')
        if (!heading.startsWith('# ')) throw new Error('В начале ' + file + ' нужен заголовок')
        return { slug, title, file, heading: heading.slice(2), html: renderGuide(lines.join('\n')) }
      })
      return 'export default ' + JSON.stringify(pages)
    },
  }
}
