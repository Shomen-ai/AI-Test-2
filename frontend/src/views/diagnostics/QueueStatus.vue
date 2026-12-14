<!-- Загрузка именованных очередей на момент последней диагностики. -->
<script setup lang="ts">
import { UiCard } from '@/shared/ui'

interface Queue {
  name: string
  running: number
  concurrency: number
  waiting: number
}

const titles: Record<string, string> = {
  ocr: 'Распознавание (ocr)',
  llm: 'Языковая модель (llm)',
  contracts: 'Проверка договоров (contracts)',
}

defineProps<{ queues: Queue[] }>()
</script>

<template>
  <UiCard title="Очереди FIFO" class="queues">
    <p class="hint">Состояние на момент проверки. В каждой очереди задачи запускаются в порядке поступления.</p>
    <div class="list">
      <section v-for="queue in queues" :key="queue.name">
        <h3>{{ titles[queue.name] ?? queue.name }}</h3>
        <dl>
          <div>
            <dt>В работе</dt>
            <dd>{{ queue.running }} из {{ queue.concurrency }}</dd>
          </div>
          <div>
            <dt>Ожидают</dt>
            <dd>{{ queue.waiting }}</dd>
          </div>
        </dl>
      </section>
    </div>
  </UiCard>
</template>

<style scoped>
.queues { padding:18px 20px }
.hint { margin:4px 0 12px }
.list { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(290px,100%),1fr)); gap:16px 32px }
.list > section { border-top:1px solid var(--line); padding-top:10px; overflow-wrap:anywhere }
h3,dl { font-size:15px }
dl { display:flex; flex-wrap:wrap; gap:8px 32px; margin:6px 0 0 }
dt { font-size:14px; color:var(--muted) }
dd { margin:0; font-weight:bold; font-variant-numeric:tabular-nums }
</style>
