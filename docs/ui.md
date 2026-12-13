# Библиотека shared/ui

Компоненты хранятся в [frontend/src/shared/ui](../frontend/src/shared/ui). Откройте «Справка → Компоненты UI», выберите имя и попробуйте пример. «Скопировать пример» копирует две части. Перенесите импорт в блок `script setup`, разметку в `template`. На странице можно проверить поведение полей без отправки данных на сервер.

## Что выбрать

| Компонент | Параметры | Поведение |
| --- | --- | --- |
| `UiButton` | `variant` равен `primary`, `secondary` или `danger`. `type` по умолчанию `button` | При `loading` или `disabled` нажатия блокируются. При загрузке устанавливается aria-busy. Текст задаётся внутри кнопки. |
| `UiInput` | `label`, необязательный `hint`, `v-model` | Поддерживает текст и числа. Нативные атрибуты type, min, max, required, autocomplete и события передаются полю. |
| `UiSelect` | `label`, `hint`, `v-model` | Варианты задаются через option. Для чисел и логических значений используйте `:value`. |
| `UiCheckbox` | `label`, `v-model`, `disabled` | Возвращает логическое значение. |
| `UiFileUpload` | `label`, `hint`, `accept`, `v-model`, `compact`, `disabled` | Выбор одного File. Тип и размер проверяет модуль. Компонент не отправляет файл на сервер. |
| `UiAlert` | `type` со значением `info`, `success`, `warning` или `error` | Текст сообщения помещается внутрь. Ошибки имеют роль alert, остальные сообщения — status. |
| `UiCard` | `title` и `as` со значением `section`, `div`, `form` или `pre` | Контейнер с необязательным заголовком. Отступы и расположение элементов определяет родительский экран. |

## Полный пример формы

```vue
<!-- Пример локальной формы. Для подключения API замените обработчик save. -->
<script setup>
import { ref } from 'vue'
import { UiAlert, UiButton, UiCard, UiInput, UiSelect } from '@/shared/ui'

const title = ref('')
const format = ref('Markdown')
const message = ref('')

function save() {
  message.value = title.value + ' · ' + format.value
}
</script>

<template>
  <UiCard as="form" class="export-form" title="Выгрузка" @submit.prevent="save">
    <UiInput v-model.trim="title" label="Название" required maxlength="50" />
    <UiSelect v-model="format" label="Формат">
      <option>Markdown</option>
      <option>JSON</option>
    </UiSelect>
    <UiButton type="submit" :disabled="!title">Предпросмотр</UiButton>
    <UiAlert v-if="message">{{ message }}</UiAlert>
  </UiCard>
</template>

<style scoped>
.export-form { display:grid; gap:16px; padding:20px }
.export-form label { display:grid; gap:6px }
</style>
```

## Правила для новых компонентов

1. Импортируйте публичные компоненты из `@/shared/ui`. Псевдоним `@` указывает на frontend/src. Компонент, который понимает структуру договора или отчёта, остаётся в папке конкретного экрана.
2. Перед добавлением общего элемента проверьте, где он повторяется. Для обычной кнопки достаточно UiButton. Для слова с привязкой к координатам OCR уместен отдельный элемент экрана.
3. Храните выбор данных, запросы API и проверку прав на стороне экрана и сервера. Общий компонент получает значения и передаёт события. Сохраняйте доступные подписи полей, видимый фокус и управление клавиатурой.
4. Берите палитру из [style.css](../frontend/src/style.css). Используйте `--navy` для заголовков, `--accent` для действий, `--muted` для пояснений, `--line` для границ и `--danger` для ошибок. Стили отдельного компонента помещайте в `style scoped`.
5. Для нового Ui-компонента создайте одноимённый файл в shared/ui, добавьте именованный экспорт в index.js и пример в [UiPlayground.vue](../frontend/src/views/guide/UiPlayground.vue). Обновите эту таблицу и [проверки компонентов](../frontend/tests/ui.test.js).
