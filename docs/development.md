# Как добавить модуль и страницу

Начните с задачи пользователя. Если меняется представление уже доступных данных, достаточно нового экрана. Если появляются собственные права, правила обработки или данные, выделите модуль в backend/app/modules.

## Пример модуля reports

Ниже приведён учебный пример для администратора. Эти файлы можно создать для проверки процесса разработки. В текущую поставку модуль reports не входит.

```text
backend/app/modules/reports/
  __init__.py          назначение модуля
  routes.py            проверка доступа и HTTP
  service.py           правила обработки
  schemas.py           модели входных и выходных данных
  repository.py        запросы к БД при необходимости
frontend/src/views/
  ReportsView.vue      экран
  reports/             части экрана по мере роста
```

### 1. Опишите вход и выход

Укажите назначение пакета в первой строке __init__.py. Создайте schemas.py в папке reports.

```python
"""Контракт сводки отчётов."""
from pydantic import BaseModel

class Summary(BaseModel):
    message: str
```

В service.py оставьте вычисления. Функции должны работать отдельно от HTTP.

```python
"""Подготовка сводки для страницы отчётов."""
from .schemas import Summary

def summary() -> Summary:
    return Summary(message="Раздел отчётов подключён")
```

### 2. Подключите маршруты и права

Создайте routes.py. Для всех маршрутов администратора используйте серверную зависимость admin_only. Для персональных данных используйте current_user и дополнительно проверяйте владельца запрошенной записи.

```python
"""Сводка отчётов доступна только администраторам."""
from fastapi import APIRouter, Depends
from app.deps import admin_only
from . import service
from .schemas import Summary

router = APIRouter(prefix="/api/reports", tags=["reports"], dependencies=[Depends(admin_only)])

@router.get("/summary", response_model=Summary)
def summary():
    return service.summary()
```

В [backend/app/main.py](../backend/app/main.py) добавьте импорт `from .modules.reports import routes as reports`. Включите `reports` в существующий цикл регистрации роутеров до монтирования статики. Перезапустите сервер и проверьте наличие GET /api/reports/summary в /api/docs. Один маршрут регистрируется один раз.

### 3. Создайте страницу

Создайте frontend/src/views/ReportsView.vue. Вызов `api` сам добавляет префикс /api и токен. Для новой страницы существующего модуля начинайте с этого шага и укажите действующий маршрут.

```vue
<!-- Сводка отчётов текущего администратора. -->
<script setup>
import { onMounted, ref } from 'vue'
import { api } from '@/api'
import { UiAlert, UiButton, UiCard } from '@/shared/ui'

const message = ref('')
const error = ref('')
const busy = ref(false)

async function load() {
  busy.value = true
  error.value = ''
  try {
    message.value = (await api('/reports/summary')).message
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<template>
  <main class="page">
    <h1>Отчёты</h1>
    <UiAlert v-if="error" type="error">{{ error }}</UiAlert>
    <UiCard v-else-if="message" class="summary">{{ message }}</UiCard>
    <UiButton :loading="busy" @click="load">Обновить</UiButton>
  </main>
</template>

<style scoped>
.summary { margin:16px 0; padding:16px }
</style>
```

### 4. Добавьте навигацию

В [router.js](../frontend/src/router.js) добавьте запись в routes перед завершающим перенаправлением. Для обычной авторизованной страницы можно опустить meta.adminOnly.

```js
{
  path: '/reports',
  name: 'reports',
  meta: { adminOnly: true },
  component: () => import('./views/ReportsView.vue'),
},
```

Внутри nav в [App.vue](../frontend/src/App.vue) поместите ссылку. Для общей страницы уберите условие видимости. Заголовки и ссылки учитывают доступность, окончательное решение о доступе всегда принимает сервер.

```vue
<router-link v-if="route.meta.session?.is_admin" to="/reports">
  Отчёты
</router-link>
```

Проверьте прямой переход на /#/reports, обновление браузера, выход и повторный вход под другим пользователем. Экраны с чувствительными данными не добавляйте в KeepAlive без явного правила очистки.

## Правила проекта

- Начинайте файл с краткого описания на русском. Для Python используйте строку документации, для Vue комментарий HTML. У форматов без поддержки комментариев сохраняйте валидный синтаксис.
- Имена каталогов и Python-файлов пишите в snake_case. Экраны именуйте по схеме ReportsView, предметные компоненты — ReportRow, общие — UiButton. Большую таблицу, форму или группу проверок с собственной логикой выносите из основного шаблона.
- Для локальных настроек используйте backend/.env. Новые переменные опишите в .env.example и инструкции. Не передавайте секреты в браузер, логи и документацию.
- Изменения хранения готовьте для SQLite и Oracle с отдельным шагом обновления, проверкой совместимости и планом отката. Используйте параметризованные запросы. Не запускайте миграции рабочей БД из страницы.
- Синхронную обработку больших файлов и инференс отделяйте от цикла событий. Ограничивайте время, размер и параллельность. Учитывайте разрыв соединения с клиентом.
- Проверяйте доступность новых пакетов для целевой ОС. Обновляйте requirements и lock-файл, затем пересобирайте автономный комплект. Не подключайте CDN и внешние сервисы из браузера.

## Что проверить перед передачей

1. Добавьте проверки успешного запроса, отказа без сессии и отказа при недостаточных правах. Для владельца данных проверьте изоляцию двух пользователей.
2. Запустите [проверки сборки](checks.md). Проверьте узкий экран, длинные значения, состояния загрузки, ошибки и пустые результаты.
3. Обновите README, [архитектуру](architecture.md) и нужную инструкцию. Чтобы вывести новый файл в справке, добавьте его в chapters в [frontend/build/guide.js](../frontend/build/guide.js). Затем пересоберите интерфейс. Указывайте только материалы, которые разрешено включить в статическую поставку.
4. Перед выпуском проверьте список файлов Git, отсутствие учётных данных, моделей и документов, затем подготовьте резервную копию и инструкцию по возврату предыдущей версии.
