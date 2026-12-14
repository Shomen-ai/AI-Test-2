<!-- Справка из локальной сборки. Раздел выбирается ссылкой и сохраняется при перезагрузке. -->
<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import chapters from 'virtual:project-guide'
import UiPlayground from './guide/UiPlayground.vue'

const route = useRoute()
const page = computed(() => chapters.find(item => item.slug === route.params.chapter) || chapters[0])
const article = ref(null)
watch(page, () => {
  const panel = article.value?.closest('.content')
  if (panel) panel.scrollTop = 0
}, { flush: 'post' })
</script>

<template>
  <main class="page guide">
    <nav aria-label="Справочник">
      <strong>Справочник</strong>
      <router-link v-for="item in chapters" :key="item.slug" :to="'/guide/' + item.slug"
        :class="{ selected: item === page }">{{ item.title }}</router-link>
    </nav>
    <article ref="article" class="card">
      <div class="source">{{ page.file }}</div>
      <h1>{{ page.heading }}</h1>
      <UiPlayground v-if="page.slug === 'ui'" />
      <!-- HTML генерируется при сборке из белого списка файлов, без данных пользователя. -->
      <div class="prose" v-html="page.html"></div>
    </article>
  </main>
</template>

<style scoped>
.guide { display:grid; grid-template-columns:215px minmax(0, 1fr); gap:28px; align-items:start }
nav { position:sticky; top:20px; display:grid; gap:4px }
nav strong { color:var(--navy); font-size:18px; padding:6px 12px 12px }
nav a { padding:9px 12px; color:var(--ink); text-decoration:none; border-radius:6px }
nav a:hover,nav .selected { color:var(--accent); background:#e2ebfb }
nav .selected { font-weight:bold }
article { padding:clamp(16px,3vw,36px); overflow-wrap:anywhere }
h1 { margin-bottom:18px }
.source { font:13px monospace; color:var(--muted); margin-bottom:16px }
.prose { line-height:1.65 }
.prose :deep(img) { display:block; max-width:100%; max-height:78vh; margin:16px auto; cursor:zoom-in }
.prose :deep(h2) { border-top:1px solid var(--line); margin-top:26px; padding-top:16px; font-size:20px }
.prose :deep(h3) { margin-top:22px; font-size:17px }
.prose :deep(p) { margin:12px 0 }
.prose :deep(ul),.prose :deep(ol) { padding-left:22px }
.prose :deep(li) { margin-bottom:8px }
.prose :deep(pre) { overflow:auto; background:#142c53; color:white; padding:16px; border-radius:8px; line-height:1.65 }
.prose :deep(code) { font-size:14px }
.prose :deep(:not(pre)>code) { padding:2px 4px; background:var(--soft); color:var(--navy); border-radius:4px }
.prose :deep(table) { border-collapse:collapse; display:block; overflow-x:auto; margin:16px 0; font-size:14px }
.prose :deep(th),.prose :deep(td) { border:1px solid var(--line); padding:10px 12px; min-width:128px; text-align:left; vertical-align:top }
.prose :deep(th) { background:var(--soft); color:var(--navy) }
.prose :deep(summary) { color:var(--accent); margin:12px 0 }
@media(max-width:850px) {
  .guide { grid-template-columns:minmax(0,1fr); gap:14px }
  nav { position:static; display:flex; flex-wrap:wrap; font-size:14px }
  nav strong { display:none }
  nav a { padding:5px 8px }
}
</style>
