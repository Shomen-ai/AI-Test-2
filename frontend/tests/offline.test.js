// Изолированная установка из пакетов Windows и работа справки без markdown-it.
import test from 'node:test'
import assert from 'node:assert/strict'
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

function isolated(t) {
  const dir = mkdtempSync(join(tmpdir(), 'AI offline test '))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  return dir
}

test('В отдельной копии без markdown-it справка остаётся безопасным текстом', async t => {
  const dir = isolated(t)
  const file = join(dir, 'guide.mjs')
  copyFileSync('build/guide.js', file)
  const { renderGuide } = await import(pathToFileURL(file))
  const result = renderGuide('Пример <script>1</script> & <img src=x>')
  assert.match(result, /Пример &lt;script&gt;/)
  assert.doesNotMatch(result, /<script|<img/)
})

test('Установка из локальных файлов Windows работает с пустым кэшем и старым node_modules', async t => {
  if (!process.env.npm_execpath) return t.skip('Запустите через npm test для проверки установки')
  const { prepareWindows } = await import('../build/offline.js')
  const root = isolated(t)
  for (const name of ['package-lock.json','package.json']) copyFileSync(name, join(root, name))
  const modules = join(root, 'node_modules')
  mkdirSync(modules)
  writeFileSync(join(modules, 'old.txt'), 'сохранить')
  const backup = prepareWindows(root, process.env.npm_execpath)
  assert.equal(readFileSync(join(backup, 'old.txt'), 'utf8'), 'сохранить')
  for (const name of ['vite/bin/vite.js','markdown-it/package.json','@esbuild/win32-x64/esbuild.exe',
    '@rollup/rollup-win32-x64-msvc/rollup.win32-x64-msvc.node']) assert.ok(existsSync(join(modules,name)), name)
  assert.equal(prepareWindows(root, process.env.npm_execpath), null)
  const lock = JSON.parse(readFileSync(join(root, 'package-lock.json')))
  lock.packages['node_modules/vite'].integrity = 'sha512-AAAA'
  writeFileSync(join(root, 'package-lock.json'), JSON.stringify(lock))
  assert.throws(() => prepareWindows(root, process.env.npm_execpath), /SHA-512/)
  assert.ok(existsSync(join(modules, 'vite/bin/vite.js')))
})
