<!-- Кнопка с блокировкой на время запроса. Для отправки формы укажите type="submit". -->
<script setup lang="ts">
const { variant = 'primary', type = 'button' } = defineProps<{
  variant?: 'primary' | 'secondary' | 'danger'
  type?: 'button' | 'submit' | 'reset'
  loading?: boolean
  disabled?: boolean
}>()
</script>

<template>
  <button :class="variant" :type="type" :disabled="disabled || loading" :aria-busy="loading || undefined">
    <slot />
  </button>
</template>

<style scoped>
.danger { color: var(--danger); border-color: currentColor }
button.danger:enabled:hover { background: var(--danger); color: white; border-color: var(--danger) }
</style>
