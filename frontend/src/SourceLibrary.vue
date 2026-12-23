<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, formatDate, type Source, type SourceKind, sourceKinds } from './api'

const sources = ref<Source[]>([])
const loading = ref(true)
const error = ref('')
const query = ref('')
const kind = ref<SourceKind | ''>('')
const controller = new AbortController()
const filtered = computed(() => {
  const word = query.value.trim().toLocaleLowerCase()
  return sources.value.filter(source =>
    (!kind.value || source.kind === kind.value) &&
    `${source.name} ${source.organization} ${source.url}`.toLocaleLowerCase().includes(word),
  )
})

async function load() {
  loading.value = true
  error.value = ''
  try {
    sources.value = await api<Source[]>('/sources', { signal: controller.signal })
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    loading.value = false
  }
}

onMounted(load)
onUnmounted(() => controller.abort())
</script>

<template>
  <header class="page-heading">
    <div>
      <h1 tabindex="-1">知识来源</h1>
      <p>登记课程标准、教育政策和教材等资料的原始出处。</p>
    </div>
    <a class="button primary" href="#/sources/new"><span class="plus" aria-hidden="true">+</span>新建来源</a>
  </header>

  <section class="panel library" aria-label="来源列表">
    <div class="library-toolbar">
      <div class="library-title">
        <h2>来源列表</h2>
        <span v-if="!loading && !error" class="count">{{ filtered.length }} 条</span>
      </div>
      <div class="filters">
        <label class="search-box">
          <span class="search-icon" aria-hidden="true"></span>
          <input v-model="query" type="search" aria-label="搜索来源名称或机构" placeholder="搜索来源名称或机构">
        </label>
        <select v-model="kind" aria-label="按来源类别筛选">
          <option value="">全部类别</option>
          <option v-for="(label, value) in sourceKinds" :key="value" :value="value">{{ label }}</option>
        </select>
      </div>
    </div>

    <div v-if="loading" class="library-state" role="status">正在读取来源…</div>
    <div v-else-if="error" class="library-state">
      <p role="alert">{{ error }}</p>
      <button class="button secondary" type="button" @click="load">重新读取</button>
    </div>
    <div v-else-if="!sources.length" class="empty-library">
      <div class="empty-illustration" aria-hidden="true"><span></span><span></span><span></span></div>
      <h3>还没有手动登记的来源</h3>
      <p>这里记录你自己添加的链接。课标和政策收在知识库里。</p>
      <a class="button secondary" href="#/knowledge">去知识检索查看课标和政策</a>
    </div>
    <div v-else-if="!filtered.length" class="library-state">
      <p>没有符合条件的来源。</p>
      <button class="text-button" type="button" @click="query = ''; kind = ''">清除筛选</button>
    </div>

    <table v-else class="sources-table">
      <thead><tr><th scope="col">来源名称</th><th scope="col">类别</th><th scope="col">核验状态</th><th scope="col">添加日期</th></tr></thead>
      <tbody>
        <tr v-for="source in filtered" :key="source.id">
          <td><a :href="`#/sources/${source.id}`">{{ source.name }}</a><small>{{ source.organization }}</small></td>
          <td><span class="category">{{ sourceKinds[source.kind] }}</span></td>
          <td><span class="status" :class="{ pending: source.review_status === 'pending' }">{{ source.review_status === 'pending' ? '待核验' : '状态待确认' }}</span></td>
          <td class="table-date">{{ formatDate(source.created_at) }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
