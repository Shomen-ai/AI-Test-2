<!-- Вход по паролю и регистрация в локальном режиме. -->
<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, setAuth } from '../api'
import { UiAlert, UiButton, UiCard, UiInput } from '../shared/ui'

const router = useRouter()
const mode = ref('login') // 'login' | 'register'
const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
// в доменном режиме регистрации нет — учётки приходят из Active Directory
const ldap = ref(false)

onMounted(async () => {
  try {
    ldap.value = (await api('/auth/mode')).ldap
  } catch { /* backend старой версии — оставляем вкладку регистрации */ }
})

async function submit() {
  error.value = ''
  busy.value = true
  try {
    const path = mode.value === 'login' ? '/auth/login' : '/auth/register'
    const res = await api(path, { method: 'POST', body: { username: username.value, password: password.value } })
    setAuth(res.token, res.username)
    router.push('/chat')
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <UiCard as="form" class="login-card" @submit.prevent="submit">
      <div class="brand"><span class="brand-mark" aria-hidden="true"></span>AI Test 2</div>
      <h1>{{ mode === 'login' ? 'Вход в систему' : 'Новый пользователь' }}</h1>
      <div v-if="!ldap" class="tabs">
        <UiButton variant="secondary" :class="{ active: mode === 'login' }" @click="mode = 'login'">Вход</UiButton>
        <UiButton variant="secondary" :class="{ active: mode === 'register' }" @click="mode = 'register'">Регистрация</UiButton>
      </div>
      <UiInput v-model.trim="username" :label="ldap ? 'Доменный логин' : 'Логин'"
        autocomplete="username" required minlength="3" maxlength="64" />
      <UiInput v-model="password" label="Пароль" type="password"
        :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" required minlength="6" />
      <UiAlert v-if="error" type="error">{{ error }}</UiAlert>
      <UiButton type="submit" :loading="busy">
        {{ busy ? '…' : mode === 'login' ? 'Войти' : 'Создать аккаунт' }}
      </UiButton>
    </UiCard>
  </div>
</template>
