// Проверка локальных tgz по lock-файлу и отдельная установка без сетевого доступа.
import { createHash } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { basename, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const bundle = fileURLToPath(new URL('../offline/win-x64/', import.meta.url))
const json = file => JSON.parse(readFileSync(file, 'utf8'))
const windows = item => (!item.os || item.os.includes('win32')) && (!item.cpu || item.cpu.includes('x64'))

function installed(directory, entries) {
  try {
    return entries.every(([name, item]) => json(join(directory, name, 'package.json')).version === item.version)
      && existsSync(join(directory, 'node_modules/vite/bin/vite.js'))
      && existsSync(join(directory, 'node_modules/@esbuild/win32-x64/esbuild.exe'))
      && existsSync(join(directory, 'node_modules/@rollup/rollup-win32-x64-msvc/rollup.win32-x64-msvc.node'))
      && (process.platform !== 'win32' || existsSync(join(directory, 'node_modules/.bin/vite.cmd')))
  } catch {
    return false
  }
}

export function prepareWindows(root, npmCli) {
  const lock = json(join(root, 'package-lock.json'))
  const entries = Object.entries(lock.packages).filter(([name, item]) => name && windows(item))
  const files = entries.map(([, item]) => {
    const name = basename(item.resolved)
    if (!/^[\w.-]+\.tgz$/.test(name)) throw new Error('Ожидался npm-архив в package-lock.json')
    const path = join(bundle, name)
    const hash = createHash('sha512').update(readFileSync(path)).digest('base64')
    if ('sha512-' + hash !== item.integrity) throw new Error('SHA-512 не совпал для ' + name)
    // Меняется только временная копия lock. npm повторно проверит integrity.
    item.resolved = 'file:./' + name
    return [path, name]
  })
  if (installed(root, entries)) return null
  if (!npmCli) throw new Error('Запустите через npm run dev или npm run build.')

  const stage = mkdtempSync(join(root, '.install-'))
  const modules = join(root, 'node_modules')
  let previous = null
  try {
    copyFileSync(join(root, 'package.json'), join(stage, 'package.json'))
    for (const [file, name] of files) copyFileSync(file, join(stage, name))
    writeFileSync(join(stage, 'package-lock.json'), JSON.stringify(lock))
    const result = spawnSync(process.execPath, [npmCli, 'ci', '--offline', '--cache=.cache',
      '--os=win32', '--cpu=x64', '--include=dev', '--include=optional', '--bin-links',
      '--no-audit', '--no-fund', '--ignore-scripts'], { cwd: stage, stdio: 'inherit' })
    if (result.error) throw result.error
    if (result.status !== 0 || !installed(stage, entries)) throw new Error('Проверьте комплект frontend/offline/win-x64')

    // npm ci очищает только staging. Существующую установку сохраняем до переключения.
    if (existsSync(modules)) {
      previous = join(root, '.previous-modules-' + basename(stage).slice(-6))
      renameSync(modules, previous)
    }
    try {
      renameSync(join(stage, 'node_modules'), modules)
    } catch (error) {
      if (previous) renameSync(previous, modules)
      throw error
    }
    return previous
  } finally {
    rmSync(stage, { recursive: true, force: true, maxRetries: 3 })
  }
}
