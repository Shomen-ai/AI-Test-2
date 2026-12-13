<!-- Выпадающий список с подписью, подсказкой и вариантами из слота. -->
<script setup lang="ts">
defineOptions({ inheritAttrs: false })
defineProps<{ label: string, hint?: string }>()
const model = defineModel<string | number | boolean>()
</script>

<template>
  <label>
    {{ label }}
    <select v-bind="$attrs" v-model="model"><slot /></select>
    <small v-if="hint" class="hint">{{ hint }}</small>
  </label>
</template>
