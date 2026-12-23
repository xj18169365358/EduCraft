<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, errorMessage } from './api'
import KnowledgeCitation from './KnowledgeCitation.vue'
import { kinds, policyStatuses, regions, subjects, trustStatuses, type ImportResult, type Overview, type SearchResponse, type SearchResult } from './knowledge'

const props = defineProps<{ queryString: string; showDocuments: boolean; canReview: boolean }>()
const overview = ref<Overview>()
const results = ref<SearchResult[]>([])
const more = ref(false)
const related = ref<string[]>([])
const loading = ref(true)
const searching = ref(false)
const importing = ref(false)
const overviewError = ref('')
const searchError = ref('')
const importError = ref('')
const notice = ref('')
const fields = ['q', 'kind', 'subject', 'region', 'stage', 'status', 'method', 'policy_state', 'published_from', 'published_to'] as const
const form = ref(Object.fromEntries(fields.map(name => [name, ''])) as Record<typeof fields[number], string>)
const draftController = new AbortController()
let searchController: AbortController | undefined
const hasLibrary = computed(() => !!overview.value?.counts.documents)

function resetFields() {
  const params = new URLSearchParams(props.queryString)
  for (const key of fields) form.value[key] = params.get(key) ?? ''
}

async function search(append = false) {
  searchController?.abort()
  const controller = new AbortController()
  searchController = controller
  if (!append) {
    results.value = []
    more.value = false
    related.value = []
  }
  if (!hasLibrary.value || props.showDocuments) return
  searchError.value = ''
  searching.value = true
  try {
    const params = new URLSearchParams(props.queryString)
    params.set('offset', String(append ? results.value.length : 0))
    const data = await api<SearchResponse>(`/knowledge/search?${params}`, { signal: controller.signal })
    if (controller.signal.aborted) return
    results.value = append ? [...results.value, ...data.results] : data.results
    more.value = data.more
    related.value = data.related
  } catch (cause) {
    if (!controller.signal.aborted) searchError.value = errorMessage(cause)
  } finally {
    if (!controller.signal.aborted) searching.value = false
  }
}

async function load() {
  loading.value = true
  overviewError.value = ''
  try {
    overview.value = await api<Overview>('/knowledge', { signal: draftController.signal })
    await search()
  } catch (cause) {
    if (!draftController.signal.aborted) overviewError.value = errorMessage(cause)
  } finally {
    loading.value = false
  }
}

const packs = {
  first: { url: '/knowledge/import-official', title: '首批官方资料' },
  expanded: { url: '/knowledge/import-official?pack=expanded', title: '地理扩展课标' },
  quality: { url: '/knowledge/import-official?pack=quality', title: '学业质量与评价建议' },
  research: { url: '/knowledge/import-research', title: '课堂反馈研究摘录' },
} as const

async function importPack(key: keyof typeof packs = 'first') {
  importing.value = true
  importError.value = ''
  notice.value = ''
  try {
    const pack = packs[key]
    const summary = await api<ImportResult>(pack.url, { method: 'POST' })
    notice.value = summary.documents_added
      ? `已导入 ${summary.documents_added} 份资料、${summary.passages_added} 条已核验摘录。`
      : summary.passages_added
        ? `已为现有资料补充 ${summary.passages_added} 条已核验摘录。`
        : `${pack.title}已在库中。`
    await load()
  } catch (cause) {
    importError.value = errorMessage(cause)
  } finally {
    importing.value = false
  }
}

function submitSearch(sample?: string) {
  if (sample !== undefined) {
    for (const key of fields) form.value[key] = ''
    form.value.q = sample
  }
  if (form.value.method === 'semantic') form.value.status = ''
  if (form.value.kind !== 'policy') {
    form.value.policy_state = form.value.published_from = form.value.published_to = ''
  }
  const params = new URLSearchParams()
  for (const name of fields) {
    const value = form.value[name].trim()
    if (value) params.set(name, value)
  }
  const query = params.toString()
  const hash = `#/knowledge${query ? `?${query}` : ''}`
  if (window.location.hash === hash) void search()
  else window.location.hash = hash
}

watch(() => [props.queryString, props.showDocuments], () => {
  resetFields()
  void search()
})
onMounted(() => {
  resetFields()
  void load()
})
onUnmounted(() => {
  draftController.abort()
  searchController?.abort()
})
</script>

<template>
  <header class="page-heading">
    <div>
      <h1 tabindex="-1">知识检索</h1>
      <p>查找课标、政策和已核验的学术摘录，直接打开对应原文。</p>
    </div>
    <div class="chain-header-actions">
      <a class="button secondary" href="#/knowledge/feeds">官方来源更新</a>
      <a class="button secondary" href="#/knowledge/catalog">书目与案例</a>
      <button v-if="canReview" class="button" :class="hasLibrary ? 'secondary' : 'primary'" type="button" :disabled="importing || loading" @click="importPack()">
        {{ importing ? '正在导入…' : '导入官方资料' }}
      </button>
    </div>
  </header>

  <p v-if="notice" class="message success" role="status">{{ notice }}</p>
  <p v-if="importError || overviewError" class="message error" role="alert">{{ importError || overviewError }}</p>
  <button v-if="overviewError" class="button secondary" type="button" @click="load">重新读取</button>
  <p v-else-if="loading" role="status">正在打开知识库…</p>
  <section v-else-if="!hasLibrary" class="panel empty-library" aria-label="空知识库">
    <h2>知识库尚未导入资料</h2>
    <p>{{ canReview ? '点击「导入官方资料」，载入已对照原页的课标和政策摘录。' : '请联系管理员或审核员导入课标和政策资料。' }}</p>
  </section>

  <template v-else-if="overview">
    <p v-if="overview.review_documents?.length" class="message citation-warning" role="status">{{ overview.review_documents.length }} 份原文检测到变化。<a href="#/knowledge/documents">查看待复核资料</a></p>
    <div class="knowledge-tabs">
      <nav aria-label="知识库视图">
        <a href="#/knowledge" :aria-current="!showDocuments ? 'page' : undefined">搜索摘录</a>
        <a href="#/knowledge/documents" :aria-current="showDocuments ? 'page' : undefined">已入库资料</a>
        <button v-if="canReview" class="text-button" type="button" :disabled="importing" @click="importPack('quality')">导入学业质量与评价建议</button>
        <button v-if="canReview" class="text-button" type="button" :disabled="importing" @click="importPack('expanded')">导入地理扩展课标</button>
        <button v-if="canReview" class="text-button" type="button" :disabled="importing" @click="importPack('research')">导入课堂反馈研究</button>
      </nav>
      <p>{{ overview.counts.documents }} 份资料 · {{ overview.counts.verified }} 条已核验<span v-if="overview.counts.pending"> · {{ overview.counts.pending }} 条待核验</span></p>
    </div>

    <section v-if="showDocuments" class="panel document-list" aria-label="已入库资料">
      <a v-for="document in overview.documents" :key="document.id" :href="`#/knowledge/documents/${document.id}`">
        <div><strong>{{ document.title }}</strong><small>{{ document.organization }} · {{ document.edition }}</small></div>
        <span v-if="overview.review_documents?.includes(document.id)" class="status pending">原文变化，待复核</span><span v-else class="category">{{ document.source_profile?.region_note || regions[document.region] }}</span>
      </a>
    </section>

    <template v-else>
      <form class="panel knowledge-search" @submit.prevent="submitSearch()">
        <div class="knowledge-search-row">
          <label class="search-box grow">
            <span class="search-icon" aria-hidden="true"></span>
            <input v-model="form.q" type="search" maxlength="120" aria-label="搜索知识库" placeholder="例如：古诗诵读、作业总量；多个词可用空格分开">
          </label>
          <button class="button primary" type="submit">搜索</button>
        </div>
        <div class="knowledge-filters">
          <select v-model="form.kind" aria-label="按资料类别筛选" @change="submitSearch()">
            <option value="">全部类别</option><option v-for="(label, value) in kinds" :key="value" :value="value">{{ label }}</option>
          </select>
          <select v-model="form.subject" aria-label="按学科筛选" @change="submitSearch()">
            <option value="">全部学科</option><option v-for="(label, value) in subjects" :key="value" :value="value">{{ label }}</option>
          </select>
          <select v-model="form.region" aria-label="按地区筛选" @change="submitSearch()">
            <option value="">全部地区</option><option v-for="(label, value) in regions" :key="value" :value="value">{{ label }}</option>
          </select>
          <select v-model="form.stage" aria-label="按学段筛选" @change="submitSearch()">
            <option value="">全部学段</option><option value="primary">小学</option><option value="middle">初中</option>
          </select>
          <select v-model="form.status" aria-label="按核验状态筛选" :disabled="form.method === 'semantic'" @change="submitSearch()">
            <option value="">仅已核验</option><option value="pending">仅待核验</option><option value="all">全部状态</option>
          </select>
          <select v-model="form.method" aria-label="检索方式" @change="submitSearch()">
            <option value="">关键词</option>
            <option value="related">相关概念</option>
            <option value="semantic">本地语义检索</option>
          </select>
          <select v-if="form.kind === 'policy'" v-model="form.policy_state" aria-label="政策效力" @change="submitSearch()">
            <option value="">全部效力状态</option>
            <option v-for="(label, key) in policyStatuses" :key="key" :value="key">{{ label }}</option>
          </select>
        </div>
        <div v-if="form.kind === 'policy'" class="knowledge-filters">
          <label class="field">发布起始日期<input v-model="form.published_from" type="date" :max="form.published_to || undefined"></label>
          <label class="field">发布结束日期<input v-model="form.published_to" type="date" :min="form.published_from || undefined"></label>
          <button class="button secondary" type="submit">按日期搜索</button>
          <button v-if="form.published_from || form.published_to" class="text-button" type="button"
            @click="form.published_from = form.published_to = ''; submitSearch()">清除日期</button>
          <span class="muted">按发布日期筛选时包含首尾两天，仅列出已核对到具体日期的政策。</span>
        </div>
        <p v-if="form.method === 'semantic'" class="muted">使用<a href="#/settings">模型设置</a>中的本地 Ollama 向量模型，对已核验摘录排序。</p>
        <div v-if="!queryString" class="sample-searches">
          <span>试搜</span>
          <button v-for="sample in ['古诗诵读', '作业总量', '形成性评价']" :key="sample" class="text-button" type="button" @click="submitSearch(sample)">{{ sample }}</button>
        </div>
      </form>

      <section class="knowledge-results" aria-label="搜索结果">
        <p v-if="related.length" class="muted">同时检索了 {{ related.join('、') }}。</p>
        <p v-if="searchError" class="message error" role="alert">{{ searchError }}</p>
        <p v-else-if="searching && !results.length" role="status">正在搜索…</p>
        <p v-else-if="!results.length" class="panel library-state">没有符合条件的摘录。可试试更短的词，或调整筛选条件。</p>
        <template v-if="results.length">
          <h2>{{ queryString ? '搜索结果' : '已核验摘录' }}</h2>
          <KnowledgeCitation v-for="result in results" :key="result.id" :passage="result" :document="result.document" :source-changed="result.source_changed">
            <p v-if="result.policy_classification" class="muted">政策效力 · {{ policyStatuses[result.policy_classification] }}
              · 发布日期 {{ result.document.official_facts?.published || (result.document.source_profile?.metadata_status === 'verified' && result.document.source_profile.reported_date) || '待核验' }}</p>
            <p v-if="result.trust_classification && result.trust_classification !== 'accepted'" class="citation-warning">资料可信度 · {{ trustStatuses[result.trust_classification] }}</p>
            <p v-if="result.publication_pending" class="citation-warning">候选入库审核尚未完成。</p>
          </KnowledgeCitation>
          <button v-if="more" class="button secondary more-results" type="button" :disabled="searching" @click="search(true)">加载更多</button>
        </template>
      </section>
    </template>
  </template>
</template>
