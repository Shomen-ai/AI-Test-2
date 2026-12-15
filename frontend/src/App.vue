<!-- Общая навигация, выход и сохранение рабочих экранов в пределах входа. -->
<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, clearAuth, getToken, getUsername } from './api'

const router = useRouter()
let currentToken = getToken()

function syncSession() {
  // При смене пользователя в соседней вкладке удаляем и локальные черновики.
  if (getToken() !== currentToken) location.reload()
}

onMounted(() => window.addEventListener('storage', syncSession))
// При первом входе RouterView пуст, пока проверяется сессия или загружается модуль.
const routeFailed = ref(false)
const stopError = router.onError(() => { routeFailed.value = true })
const stopNavigation = router.afterEach((_to, _from, failure) => {
  if (!failure) {
    currentToken = getToken()
    routeFailed.value = false
  }
})
onBeforeUnmount(() => {
  stopError()
  stopNavigation()
  window.removeEventListener('storage', syncSession)
})

function reload() {
  location.reload()
}

function logout() {
  // Запрос уходит с прежним токеном. Закрываем экран сразу, даже без связи.
  api('/auth/logout', { method: 'POST' }).catch(() => {})
  clearAuth()
  router.replace('/login')
}
</script>

<template>
  <router-view v-slot="{ Component, route }">
    <main v-if="!Component" class="page">
      <p v-if="routeFailed" role="alert">Не удалось загрузить раздел. Проверьте запуск интерфейса и обновите страницу.</p>
      <p v-else role="status">Открываем приложение… Если загрузка затянулась, проверьте запуск бэкенда.</p>
      <button class="primary" @click="reload">Обновить страницу</button>
    </main>
    <component v-else-if="route.name === 'login'" :is="Component" />
    <div v-else class="workspace">
      <header class="topbar">
        <div class="brand"><span class="brand-mark" aria-hidden="true"></span>AI Test 2</div>
        <nav class="sections" aria-label="Разделы">
          <router-link to="/chat">
            <svg viewBox="0 0 24 24"><path d="M5 18H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 4zM7 9h10M7 13h6"/></svg>
            Чат
          </router-link>
          <router-link to="/ocr">
            <svg viewBox="0 0 24 24"><path d="M3 8V3h5m8 0h5v5m0 8v5h-5m-8 0H3v-5M8 9h8m-8 3h8m-8 3h5"/></svg>
            Распознавание
          </router-link>
          <router-link to="/contracts">
            <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M14 3H5v18h14V8l-5-5v5h5M8 12h8M8 16h5"/></svg>
            Договоры
          </router-link>
          <router-link v-if="route.meta.session?.is_admin" to="/admin">
            <svg viewBox="0 0 24 24"><path d="M3 7h3m5 0h10M3 17h10m5 0h3"/><circle cx="8.5" cy="7" r="2.5"/><circle cx="15.5" cy="17" r="2.5"/></svg>
            Настройки
          </router-link>
          <router-link v-if="route.meta.session?.is_admin" to="/diagnostics">
            <svg viewBox="0 0 24 24"><path d="M2 12h5l3-9 4 18 3-9h5"/></svg>
            Диагностика
          </router-link>
          <router-link to="/guide" :class="{ 'router-link-active': route.name === 'guide' }">
            <svg viewBox="0 0 24 24"><path d="M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14"/></svg>
            Справка
          </router-link>
        </nav>
        <div class="account">
          <span>{{ route.meta.session?.username || getUsername() }}</span>
          <button class="ghost" @click="logout">Выйти</button>
        </div>
      </header>
      <div class="content">
        <p v-if="routeFailed" class="banner error" role="alert">
          Раздел не загрузился. Сохраните текущую работу и обновите страницу.
          <button @click="reload">Обновить страницу</button>
        </p>
        <!-- При выходе ветка целиком размонтируется вместе с кэшем и запросами. -->
        <KeepAlive include="ChatView,OcrScreen,ContractsView">
          <component :is="Component" />
        </KeepAlive>
      </div>
    </div>
  </router-view>
</template>

<style scoped>
/* Сохраняем место для имени и выхода в шапке с шестью разделами. */
@media (min-width:1151px) and (max-width:1380px) {
  .topbar { gap:20px; padding:0 18px }
  .sections :deep(a) { padding:0 10px }
}
</style>
