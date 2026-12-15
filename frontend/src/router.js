// Маршруты экранов и проверка прав перед переходом.
import { createRouter, createWebHashHistory } from 'vue-router'
import { getSession, getToken } from './api'
import LoginView from './views/LoginView.vue'
import ChatView from './views/ChatView.vue'
import OcrScreen from './views/ocr/OcrScreen.vue'
import AdminView from './views/AdminView.vue'

// На изолированной машине статику отдаёт FastAPI без серверных перенаправлений.
const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/login', name: 'login', component: LoginView },
    { path: '/chat', name: 'chat', component: ChatView },
    { path: '/ocr', name: 'ocr', component: OcrScreen },
    { path: '/contracts', name: 'contracts', component: () => import('./views/ContractsView.vue') },
    { path: '/admin', name: 'admin', component: AdminView, meta: { adminOnly: true } },
    { path: '/diagnostics', name: 'diagnostics', meta: { adminOnly: true },
      component: () => import('./views/DiagnosticsView.vue') },
    { path: '/guide/:chapter?', name: 'guide', component: () => import('./views/GuideView.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/chat' },
  ],
})

router.beforeEach(async (to) => {
  const token = getToken()
  if (to.name === 'login') return token ? '/chat' : true
  if (!token) return '/login'

  // Права проверяем и для прямой ссылки. Шапка использует тот же ответ,
  // а сервер независимо проверяет права на каждое обращение к настройкам.
  try {
    to.meta.session = await getSession()
  } catch {
    // Без подтверждения прав настройки остаются закрыты.
    to.meta.session = null
  }
  if (getToken() !== token) return getToken() ? '/chat' : '/login'
  if (to.meta.adminOnly && !to.meta.session?.is_admin) return '/chat'
})

export default router
