<!-- Поле ввода с подписью и подсказкой. Ограничения и события получает сам input. -->
<script setup lang="ts">
defineOptions({ inheritAttrs: false })
defineProps<{ label: string, hint?: string }>()
const model = defineModel<string | number>()
</script>

<template>
  <label>
    {{ label }}
    <input v-bind="$attrs" v-model="model" />
    <small v-if="hint" class="hint">{{ hint }}</small>
  </label>
</template>
