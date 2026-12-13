// Проверяем, что встроенная справка сохраняет примеры и не запрашивает внешние файлы.
import test from 'node:test'
import assert from 'node:assert/strict'
import { renderGuide } from '../build/guide.js'

test('Ссылки на инструкции ведут на страницы справки, исходники отмечены текстом', () => {
  const result = renderGuide('[Установка](docs/setup.md) [Код](backend/app/main.py)')
  assert.match(result, /href="#\/guide\/setup"/)
  assert.ok(result.includes('backend/app/main.py'))
  assert.ok(!result.includes('href="backend/'))
})

test('Примеры в справке остаются текстом, внешняя картинка не загружается', () => {
  const result = renderGuide('<script>alert(1)</script>\n\n![photo](https://example.org/a.png)')
  assert.doesNotMatch(result, /<script|<img/)
  assert.match(result, /&lt;script&gt;/)
})
