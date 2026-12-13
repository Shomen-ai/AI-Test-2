<!-- Выбор одного файла кликом или перетаскиванием. Отправкой управляет внешний экран. -->
<script setup lang="ts">
const { label = 'Выбрать файл' } = defineProps<{
  label?: string
  accept?: string
  hint?: string
  compact?: boolean
  disabled?: boolean
}>()
const file = defineModel<File | null>()

function select(event: Event) {
  const input = event.target as HTMLInputElement
  const next = input.files?.[0]
  if (next) file.value = next
  // Позволяем повторно выбрать изменённый документ с тем же именем.
  input.value = ''
}
</script>

<template>
  <label class="picker" :class="{ compact }">
    <input type="file" :aria-label="label" :accept="accept" :disabled="disabled" @change="select">
    <svg v-if="!compact" aria-hidden="true" width="48" height="48" viewBox="0 0 48 48" fill="none">
      <rect width="48" height="48" rx="14" fill="var(--soft)"/>
      <path d="M24 29V13m-7 7 7-7 7 7M12 27v5a3 3 0 0 0 3 3h18a3 3 0 0 0 3-3v-5"
        stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
    <strong>{{ file?.name || label }}</strong>
    <span v-if="file || hint">{{ file ? 'Выбрать другой файл' : hint }}</span>
  </label>
</template>

<style scoped>
.picker { position:relative; display:block; overflow-wrap:anywhere; font-size:14px }
.picker:focus-within { outline:3px solid var(--accent); outline-offset:3px }
input { position:absolute; inset:0; width:100%; height:100%; opacity:0; cursor:pointer }
input:disabled { cursor:wait }
svg { display:block; margin:0 auto 15px }
span { display:block; color:var(--accent); font-size:13px }
.picker:not(.compact) { padding:36px 14px; text-align:center; border:1.5px dashed #82a2df; border-radius:var(--radius); background:#f6f9ff }
.picker:not(.compact):hover { background:var(--soft) }
.picker:not(.compact) strong { font-size:16px; color:var(--accent) }
.picker:not(.compact) span { color:var(--muted); margin-top:6px }
</style>
