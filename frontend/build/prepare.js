// npm запускает эту проверку перед dev и build. На других ОС используем штатный npm ci.
import { fileURLToPath } from 'node:url'
import { prepareWindows } from './offline.js'

if (process.platform === 'win32') {
  if (process.arch !== 'x64') throw new Error('Автономный комплект рассчитан на Node.js x64.')
  const previous = prepareWindows(fileURLToPath(new URL('../', import.meta.url)), process.env.npm_execpath)
  if (previous) console.info('Старые пакеты сохранены в', previous)
}
