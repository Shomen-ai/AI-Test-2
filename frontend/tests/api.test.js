// Проверки потоковых ответов, сессий и загрузки документов.
import test from 'node:test'
import assert from 'node:assert/strict'
import * as api from '../src/api.js'

const store = new Map()
globalThis.localStorage = { getItem:k=>store.get(k), setItem:(k,v)=>store.set(k,v), removeItem:k=>store.delete(k) }
globalThis.location = {hash:'#/chat'}

test('Серверный поток SSE с CRLF и пробелами между словами', async () => {
  const events = []
  globalThis.fetch = async () => new Response('event: delta\r\ndata:  текст\r\n\r\nevent: done\r\ndata: {}\r\n\r\n')
  await api.streamChat(12, 'Вопрос', {onDelta:x=>events.push(x),onDone:()=>events.push('ok')})
  assert.deepEqual(events,[' текст','ok'])
})
test('Запоздалый 401 не удаляет новую сессию', async () => {
  api.setAuth('old', 'test')
  globalThis.fetch = async () => {api.setAuth('new','test'); return new Response('',{status:401})}
  await assert.rejects(api.api('/auth/me'))
  assert.equal(api.getToken(),'new')
})
test('Совместные запросы роли и повторное чтение с сервера', async () => {
  let calls = 0
  globalThis.fetch = async () => {calls++;return Response.json({is_admin:true})}
  await Promise.all([api.getSession(),api.getSession()])
  assert.equal(calls,1)
  await api.getSession()
  assert.equal(calls,2)
})
test('Скан идёт только в модуль OCR с токеном платформы', async () => {
  api.setAuth('abc','test')
  const file={name:'1.PDF',size:10}
  globalThis.fetch = async (url,opt) => {
    assert.equal(url,'/api/ocr/pdf?force=1&preview=1')
    assert.equal(opt.headers.Authorization,'Bearer abc')
    assert.equal(opt.body,file)
    return Response.json({pages:[]})
  }
  assert.deepEqual(await api.recognizeDocument(file,true),{pages:[]})
  await assert.rejects(api.recognizeDocument({name:'x.doc'},false), /PDF/)
})
