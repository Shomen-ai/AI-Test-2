<!-- Список диалогов, история и получение ответа модели по частям. -->
<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, streamChat } from '../api'
import { UiAlert, UiButton } from '../shared/ui'

const dialogs = ref([])
const activeId = ref(null)
const activeDialog = computed(() => dialogs.value.find((d) => d.id === activeId.value))
const messages = ref([])
const messagesEl = ref(null)
const draft = ref('')
const loading = ref(true)
const busy = ref(false)
const locked = computed(() => loading.value || busy.value)
const status = ref('')
const error = ref('')
const llmWarning = ref('')
const model = ref('')
const thinkSupported = ref(false)
const think = ref(true)
const historyOpen = ref(false)
const controller = new AbortController()
const { signal } = controller
onBeforeUnmount(() => controller.abort())

// Возвращаясь из настроек, обновляем статус, но сохраняем ручной выбор
// «Размышлений», пока модель и её настройки не менялись.
let previousSettings
let healthRequest = 0
onActivated(async () => {
  const request = ++healthRequest
  try {
    const res = await api('/llm/health', { signal })
    if (request !== healthRequest) return
    llmWarning.value = res.worker_available === false
      ? 'Сервер модели недоступен. Запустите scripts/run_llm.cmd и обновите страницу.'
      : res.ok ? '' : 'Локальная модель недоступна. Проверьте каталог GGUF.'
    model.value = res.loaded || ''
    thinkSupported.value = !!res.thinking_supported
    const settings = JSON.stringify([res.loaded, res.thinking_supported, res.thinking_default])
    if (previousSettings !== settings) think.value = res.thinking_default !== false
    previousSettings = settings
  } catch {
    if (request === healthRequest) llmWarning.value = 'Не удалось проверить доступность модели.'
  }
})

function scrollDown() {
  nextTick(() => {
    const el = messagesEl.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

// Список и сообщения меняются последовательно. Пока загружается история
// или идёт ответ, нельзя переключить диалог или удалить его.
async function updateHistory(action) {
  if (busy.value) return
  loading.value = true
  error.value = ''
  try {
    await action()
    historyOpen.value = false
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function selectDialog(id) {
  const history = await api(`/dialogs/${id}/messages`, { signal })
  messages.value = history
  activeId.value = id
  scrollDown()
}

async function newDialog() {
  const d = await api('/dialogs', { method: 'POST', body: {}, signal })
  dialogs.value.unshift(d)
  activeId.value = d.id
  messages.value = []
}

async function removeDialog(id) {
  if (!confirm('Удалить диалог вместе с сообщениями?')) return
  await api(`/dialogs/${id}`, { method: 'DELETE', signal })
  dialogs.value = dialogs.value.filter((d) => d.id !== id)
  if (activeId.value === id) {
    activeId.value = null
    messages.value = []
    if (dialogs.value.length) await selectDialog(dialogs.value[0].id)
  }
}

onMounted(() => updateHistory(async () => {
  dialogs.value = await api('/dialogs', { signal })
  if (dialogs.value.length) await selectDialog(dialogs.value[0].id)
}))

let tmpSeq = 0
async function send() {
  const text = draft.value.trim()
  if (!text || locked.value) return
  busy.value = true
  error.value = ''
  let started = false
  const offset = messages.value.length
  try {
    if (!activeDialog.value) await newDialog()
    const dialog = activeDialog.value
    draft.value = ''
    tmpSeq++
    messages.value.push(
      { id: `tmp-u-${tmpSeq}`, role: 'user', content: text },
      { id: `tmp-a-${tmpSeq}`, role: 'assistant', content: '', thinking: '' },
    )
    // Читаем объекты обратно из реактивного массива, чтобы Vue показывал
    // каждую порцию ответа по мере поступления, до завершения потока.
    const user = messages.value[offset]
    const assistant = messages.value[offset + 1]
    scrollDown()
    status.value = 'Ожидание модели…'
    await streamChat(dialog.id, text, {
      signal,
      think: thinkSupported.value ? think.value : undefined,
      onStart(meta) {
        started = true
        status.value = ''
        if (meta.dialog_title) dialog.title = meta.dialog_title
        if (meta.user_message_id) user.id = meta.user_message_id
      },
      onStatus(message) { status.value = message },
      onThink(chunk) {
        status.value = ''
        assistant.thinking += chunk
        scrollDown()
      },
      onDelta(delta) {
        status.value = ''
        assistant.content += delta
        scrollDown()
      },
      onDone(meta) {
        if (meta.assistant_message_id) assistant.id = meta.assistant_message_id
      },
      onError(message) { error.value = message },
    })
  } catch (e) {
    error.value = e.message
  } finally {
    if (error.value && !started) {
      // Например, слишком длинный запрос не попадает в историю на сервере.
      messages.value.splice(offset)
      draft.value = text
    } else if (error.value && !messages.value[offset + 1]?.content) {
      messages.value.splice(offset + 1)
    }
    busy.value = false
    status.value = ''
    scrollDown()
  }
}

function onComposerKeydown(e) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    send()
  }
}
</script>

<template>
  <div class="chat-layout">
    <aside class="sidebar">
      <div class="sidebar-head">
        <UiButton :disabled="locked" @click="updateHistory(newDialog)">
          <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14M12 5v14"/></svg>
          Новый диалог
        </UiButton>
        <UiButton variant="secondary" class="mobile-history" :aria-expanded="historyOpen" aria-controls="history"
          @click="historyOpen = !historyOpen">{{ historyOpen ? 'Свернуть' : 'История' }}</UiButton>
      </div>
      <nav id="history" class="dialog-list" :class="{ open: historyOpen }" aria-label="История диалогов">
        <h2>История</h2>
        <div v-for="d in dialogs" :key="d.id" class="dialog-item" :class="{ active: d.id === activeId }">
          <UiButton variant="secondary" class="dialog-title" :title="d.title" :aria-current="d.id === activeId" :disabled="locked"
            @click="updateHistory(() => selectDialog(d.id))">{{ d.title }}</UiButton>
          <UiButton variant="secondary" class="del" :aria-label="'Удалить диалог ' + d.title" title="Удалить диалог"
            :disabled="locked" @click="updateHistory(() => removeDialog(d.id))">
            <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 6h16M9 6V3h6v3m3 0-1 15H7L6 6m4 4v7m4-7v7"/></svg>
          </UiButton>
        </div>
        <p v-if="!loading && !dialogs.length" class="hint">Здесь появятся ваши диалоги</p>
      </nav>
    </aside>

    <main class="chat-main">
      <header class="chat-head">
        <h1>{{ activeDialog?.title || 'Чат' }}</h1>
        <span v-if="model && !llmWarning" class="model" :title="model">{{ model }}</span>
      </header>
      <UiAlert v-if="llmWarning" type="warning">{{ llmWarning }}</UiAlert>
      <UiAlert v-if="error" type="error">{{ error }}</UiAlert>

      <section ref="messagesEl" class="messages" role="log" aria-label="Сообщения" :aria-busy="busy">
        <div v-if="loading && !messages.length" class="empty-chat hint">Загружаем историю…</div>
        <div v-else-if="!messages.length" class="empty-chat">
          <span class="brand-mark" aria-hidden="true"></span>
          <h2>Чем могу помочь?</h2>
          <p>Задайте вопрос, попросите объяснить сложную тему<br />или подготовить черновик письма.</p>
        </div>
        <div v-for="m in messages" :key="m.id" class="msg" :class="m.role">
          <details v-if="m.thinking" class="thinking">
            <summary>Размышления модели</summary>
            <pre>{{ m.thinking }}</pre>
          </details>
          <div class="bubble">
            <span v-if="m.role === 'assistant' && !m.content && busy" class="typing">
              {{ status || 'Готовлю ответ…' }}
            </span>
            <template v-else>{{ m.content }}</template>
          </div>
        </div>
      </section>

      <form class="composer" @submit.prevent="send">
        <textarea v-model="draft" rows="2" maxlength="32000" placeholder="Напишите сообщение…"
          aria-label="Сообщение" :readonly="busy" @keydown="onComposerKeydown"></textarea>
        <div class="composer-actions">
          <label v-if="thinkSupported" class="think-toggle">
            <input type="checkbox" v-model="think" :disabled="busy" />Размышления
          </label>
          <span class="key-hint hint">Shift + Enter для переноса строки</span>
          <UiButton type="submit" :loading="busy" :disabled="locked || !draft.trim()">
            {{ busy ? 'Отправлено' : 'Отправить' }}
            <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 20V4m-7 7 7-7 7 7"/></svg>
          </UiButton>
        </div>
      </form>
    </main>
  </div>
</template>
