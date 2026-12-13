<!-- Живые примеры библиотеки shared/ui. Локальные действия не обращаются к серверу. -->
<script setup>
import { computed, ref } from 'vue'
import { UiCheckbox, UiFileUpload, UiAlert, UiButton, UiCard, UiInput, UiSelect } from '../../shared/ui'

const examples = {
  UiButton: '<UiButton :loading="busy" @click="save">Сохранить</UiButton>',
  UiInput: '<UiInput v-model="title" label="Название" hint="До 50 символов" maxlength="50" />',
  UiSelect: '<UiSelect v-model="format" label="Формат">\n  <option>Markdown</option>\n  <option>JSON</option>\n</UiSelect>',
  UiCheckbox: '<UiCheckbox v-model="enabled" label="Показать подсказки" />',
  UiFileUpload: '<UiFileUpload v-model="file" label="Выберите PDF" accept=".pdf" />',
  UiCard: '<UiCard title="Документы">Выберите файл для сверки.</UiCard>',
  UiAlert: '<UiAlert type="warning">Сверьте сумму с оригиналом.</UiAlert>',
}
const active = ref('UiButton')
const title = ref('Договор поставки')
const format = ref('Markdown')
const file = ref(null)
const enabled = ref(false)
const busy = ref(false)
const notice = ref('')
const code = computed(() => "import { " + active.value + " } from '@/shared/ui'\n\n" + examples[active.value])

async function copy() {
  try {
    await navigator.clipboard.writeText(code.value)
    notice.value = 'Пример скопирован'
  } catch {
    notice.value = 'Скопируйте текст из блока вручную'
  }
}
</script>

<template>
  <section class="demo" aria-label="Примеры компонентов">
    <div class="choices">
      <UiButton v-for="name in Object.keys(examples)" :key="name" :aria-pressed="name === active"
        :variant="active === name ? 'primary' : 'secondary'" @click="active = name; notice = ''">{{ name }}</UiButton>
    </div>
    <div class="preview">
      <template v-if="active === 'UiButton'">
        <UiButton :loading="busy" @click="busy = true">{{ busy ? 'Сохранение…' : 'Сохранить' }}</UiButton>
        <UiButton variant="secondary" @click="busy = false">Сбросить</UiButton>
        <UiButton variant="danger" disabled>Удалить</UiButton>
      </template>
      <UiInput v-else-if="active === 'UiInput'" v-model="title" label="Название" hint="До 50 символов" maxlength="50" />
      <UiSelect v-else-if="active === 'UiSelect'" v-model="format" label="Формат">
        <option>Markdown</option><option>JSON</option>
      </UiSelect>
      <UiCheckbox v-else-if="active === 'UiCheckbox'" v-model="enabled" label="Показать подсказки" />
      <UiFileUpload v-else-if="active === 'UiFileUpload'" v-model="file" label="Выберите PDF" accept=".pdf" />
      <UiCard v-else-if="active === 'UiCard'" title="Документы">Выберите файл для сверки.</UiCard>
      <UiAlert v-else type="warning">Сверьте сумму с оригиналом.</UiAlert>
    </div>
    <pre><code>{{ code }}</code></pre>
    <div class="choices">
      <UiButton variant="secondary" @click="copy">Скопировать пример</UiButton>
      <small role="status">{{ notice }}</small>
    </div>
  </section>
</template>

<style scoped>
.demo { margin-bottom:26px }
.choices,.preview { display:flex; flex-wrap:wrap; align-items:center; gap:8px }
.preview { margin-top:14px; padding:20px; border:1px dashed #9fb3d5; border-radius:8px; background:var(--bg) }
.preview > label:not(.picker):not(:has(input[type=checkbox])) { display:grid; gap:4px }
.preview .picker { flex:1 }
.preview .card { padding:16px }
pre { background:#142c53; color:white; padding:16px; font-size:14px; overflow:auto; border-radius:8px }
</style>
