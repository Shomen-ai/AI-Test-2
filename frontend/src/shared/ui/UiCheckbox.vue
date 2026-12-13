<!-- Двухпозиционный флажок с видимой подписью и логическим значением. -->
<script setup lang="ts">
defineProps<{ label: string, disabled?: boolean }>()
const checked = defineModel<boolean>()
</script>

<template>
  <label><input type="checkbox" v-model="checked" :disabled="disabled"> {{ label }}</label>
</template>

<style scoped>
label { cursor:pointer; font-size:14px }
input { width:17px; height:17px; vertical-align:middle; margin:0 5px 2px 0 }
</style>
