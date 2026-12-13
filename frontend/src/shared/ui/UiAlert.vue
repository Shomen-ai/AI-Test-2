<!-- Уведомление с приоритетным озвучиванием ошибок. -->
<script setup lang="ts">
const { type = 'info' } = defineProps<{
  type?: 'error' | 'info' | 'success' | 'warning'
}>()
</script>

<template>
  <p class="banner" :class="type === 'warning' ? 'warn' : type" :role="type === 'error' ? 'alert' : 'status'">
    <slot />
  </p>
</template>

<style scoped>
.info { background: var(--soft); color: var(--navy) }
</style>
