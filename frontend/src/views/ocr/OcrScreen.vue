<!-- Ошибка экрана OCR не должна скрывать навигацию и повреждать кэш других разделов. -->
<script setup lang="ts">
import { onErrorCaptured, ref } from 'vue'
import OcrView from '../OcrView.vue'

const failed = ref(false)

onErrorCaptured(() => {
  // Сообщение может содержать данные из файла. В интерфейсе оставляем безопасное пояснение.
  failed.value = true
  return false
})
</script>

<template>
  <main v-if="failed" class="page">
    <h1>Распознавание документов</h1>
    <p role="alert" class="banner error">
      Не удалось отобразить экран распознавания. Откройте форму заново и повторно выберите файл.
    </p>
    <button class="primary" @click="failed = false">Попробовать снова</button>
  </main>
  <OcrView v-else />
</template>
