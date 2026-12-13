<!-- Карточка с необязательным заголовком и выбором корневого элемента. -->
<script setup lang="ts">
const { as = 'section' } = defineProps<{
  as?: 'section' | 'div' | 'form' | 'pre'
  title?: string
}>()
</script>

<template>
  <component :is="as" class="card">
    <h2 v-if="title">{{ title }}</h2>
    <slot />
  </component>
</template>
