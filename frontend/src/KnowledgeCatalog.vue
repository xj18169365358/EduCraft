<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, errorMessage } from './api'
import { kinds, origins, regions, stages, subjects, type FeedCandidate, type KnowledgeDocument, type SourceProfile } from './knowledge'
import { grades } from './planning'

type Kind = keyof typeof kinds
type Origin = keyof typeof origins
const props = defineProps<{ canReview: boolean; candidateId: string | null }>()
const allowed: Record<Kind, Origin[]> = {
  textbook: ['official', 'publisher', 'teacher_authorized'],
  research: ['academic', 'publisher'],
  case: ['official', 'teacher_authorized', 'ai_simulation'],
  curriculum: ['official'],
  policy: ['official'],
}
const initial = {
  kind: 'textbook' as Kind, origin: 'official' as Origin, title: '', organization: '', edition: '',
  url: '', subject: 'chinese', region: 'national', region_note: '', stage: 'primary', grade: '', school_system: '',
  volume: '', unit: '', topic: '', keywords: '', author: '', reported_date: '', implementation: '', identifier: '',
  method: '', applicability: '', use_note: '', excerpt_permission: false,
  file_format: 'html', page_count: null as number | null, replaces: null as string | null,
}
const form = ref({ ...initial })
const open = ref(false)
const candidate = ref<FeedCandidate>()
const busy = ref(false)
const query = ref('')
const filter = ref<Kind | ''>('')
const error = ref('')
const note = ref('')
const more = ref(false)
const docs = ref<KnowledgeDocument[]>([])
const existing = ref<KnowledgeDocument[]>([])
const controller = new AbortController()
const earlierVersions = computed(() => existing.value.filter(item => item.kind === form.value.kind &&
  item.subject === form.value.subject && item.region === form.value.region))
const validGrades = computed(() => form.value.stage === 'primary' ? grades.slice(0, 6) : grades.slice(6))

watch(() => form.value.kind, kind => {
  form.value.origin = allowed[kind][0]!
  if (kind === 'policy' && !/^\d{4}-\d{2}-\d{2}$/.test(form.value.reported_date)) form.value.reported_date = ''
  form.value.excerpt_permission = false
  form.value.replaces = null
})
watch(() => [form.value.stage, form.value.subject, form.value.region], () => {
  if (!validGrades.value.includes(form.value.grade)) form.value.grade = ''
  form.value.replaces = null
})
watch(() => form.value.origin, origin => {
  if (origin === 'ai_simulation') {
    form.value.excerpt_permission = false
    form.value.url = ''
    form.value.file_format = 'html'
    form.value.page_count = null
  }
})

async function run(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await task()
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function refresh() {
  const result = await api<{ documents: KnowledgeDocument[]; more: boolean }>(
    `/knowledge/catalog?${new URLSearchParams({ q: query.value, kind: filter.value })}`, { signal: controller.signal },
  )
  docs.value = result.documents
  more.value = result.more
}

function showForm() {
  open.value = !open.value
  if (open.value) return run(async () => {
    existing.value = (await api<{ documents: KnowledgeDocument[] }>('/knowledge', { signal: controller.signal })).documents
  })
}

function create() {
  return run(async () => {
    const data = { ...form.value, page_count: form.value.file_format === 'pdf' ? form.value.page_count : null,
      candidate_id: candidate.value?.id ?? null }
    const record = await api<KnowledgeDocument>('/knowledge/catalog', {
      method: 'POST', body: JSON.stringify(data), signal: controller.signal,
    })
    window.location.hash = `/knowledge/documents/${record.id}`
  })
}

function importReferences(cases = false) {
  return run(async () => {
    const endpoint = cases ? 'import-cases' : 'import-references'
    const result = await api<{ added: number }>(`/knowledge/catalog/${endpoint}`, { method: 'POST', signal: controller.signal })
    const label = cases ? '天宫课堂公开课目录' : '阶段 0 核对过的教材目录和研究书目'
    note.value = result.added ? `已登记 ${result.added} 条${label}。` : `${label}已登记。`
    query.value = ''
    filter.value = cases ? 'case' : ''
    await refresh()
  })
}

function status(profile: SourceProfile | null) {
  if (profile?.origin === 'ai_simulation') return 'AI 模拟案例'
  return profile?.metadata_status === 'verified' ? '书目信息已核对' : '书目信息待核验'
}

onMounted(() => void run(async () => {
  await refresh()
  if (props.candidateId && props.canReview) {
    const item = await api<FeedCandidate>(`/knowledge/feeds/candidates/${props.candidateId}`, { signal: controller.signal })
    if (item.status !== 'downloaded' || !item.file_format) {
      error.value = '请先在官方来源更新页取得候选原文。'
      return
    }
    candidate.value = item
    const beijing = new URL(item.url).hostname === 'www.beijing.gov.cn'
    form.value = { ...initial, title: item.title, url: item.url, file_format: item.file_format,
      kind: 'policy', stage: 'all', subject: 'general', region: beijing ? 'beijing' : 'national' }
    open.value = true
    existing.value = (await api<{ documents: KnowledgeDocument[] }>('/knowledge', { signal: controller.signal })).documents
  }
}))
onUnmounted(() => controller.abort())
</script>

<template>
  <a class="back-link" :href="candidate ? '#/knowledge/feeds' : '#/knowledge'"><span aria-hidden="true">←</span> {{ candidate ? '返回官方来源更新' : '返回知识检索' }}</a>
  <header class="page-heading">
    <div><h1 tabindex="-1">书目与案例</h1><p>按版本登记教材、论文和教学案例，也可登记地方政策及新增课标。</p></div>
    <div class="chain-header-actions">
      <button v-if="canReview" class="button secondary" type="button" :disabled="busy" @click="importReferences()">导入报告书目</button>
      <button v-if="canReview" class="button secondary" type="button" :disabled="busy" @click="importReferences(true)">导入天宫课堂目录</button>
      <button class="button primary" type="button" :disabled="busy" :aria-expanded="open" @click="showForm">登记资料</button>
    </div>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <p v-if="note" class="message success" role="status">{{ note }}</p>

  <form v-if="open" class="panel chain-card plan-create" @submit.prevent="create">
    <h2>登记资料</h2>
    <div class="form-grid plan-fields">
      <label class="field">类别<select v-model="form.kind"><option v-for="(label, id) in kinds" :key="id" :value="id" :disabled="!!candidate && id !== 'policy' && id !== 'curriculum'">{{ label }}</option></select></label>
      <label class="field">出处类型<select v-model="form.origin"><option v-for="id in allowed[form.kind]" :key="id" :value="id">{{ origins[id] }}</option></select></label>
      <label class="field full-width">标题<input v-model.trim="form.title" required maxlength="180"></label>
      <label class="field">发布机构、出版社或期刊<input v-model.trim="form.organization" required maxlength="120"></label>
      <label class="field">版次或卷期<input v-model.trim="form.edition" required maxlength="80" placeholder="未确认时填写待核验"></label>
      <label v-if="form.origin !== 'ai_simulation'" class="field full-width">原始网址<input v-model.trim="form.url" type="url" required maxlength="2040" placeholder="https://" :readonly="!!candidate"></label>
      <label class="field">作者<input v-model.trim="form.author" maxlength="180"></label>
      <label class="field">发布日期或出版年<input v-model.trim="form.reported_date" :type="form.kind === 'policy' ? 'date' : 'text'" maxlength="180"></label>
      <label class="field">学科<select v-model="form.subject"><option v-for="(label, id) in subjects" :key="id" :value="id">{{ label }}</option></select></label>
      <label class="field">地区<select v-model="form.region"><option v-for="(label, id) in regions" :key="id" :value="id">{{ label }}</option></select></label>
      <label v-if="form.region === 'other'" class="field">具体地区<input v-model.trim="form.region_note" maxlength="180" required placeholder="例如：上海市"></label>
      <label class="field">学段<select v-model="form.stage"><option v-for="(label, id) in stages" :key="id" :value="id" :disabled="id === 'all' && form.kind === 'textbook'">{{ label }}</option></select></label>
      <template v-if="form.kind === 'textbook'">
        <label class="field">年级<select v-model="form.grade" required><option value="">请选择</option><option v-for="item in validGrades" :key="item">{{ item }}</option></select></label>
        <label class="field">册次<input v-model.trim="form.volume" required maxlength="180"></label>
        <label class="field">学制<input v-model.trim="form.school_system" maxlength="180"></label>
        <label class="field">ISBN<input v-model.trim="form.identifier" maxlength="180"></label>
        <label class="field">单元<input v-model.trim="form.unit" maxlength="180"></label>
        <label class="field">课文或章节<input v-model.trim="form.topic" maxlength="180"></label>
      </template>
      <template v-if="form.kind === 'research'">
        <label class="field">DOI<input v-model.trim="form.identifier" maxlength="180"></label>
        <label class="field">研究方法<input v-model.trim="form.method" maxlength="700" placeholder="未查阅本文时留空"></label>
      </template>
      <label v-if="form.kind === 'curriculum' || form.kind === 'policy'" class="field">实施日期或时间说明<input v-model.trim="form.implementation" maxlength="180"></label>
      <label v-if="form.origin !== 'ai_simulation'" class="field">原文格式<select v-model="form.file_format" :disabled="!!candidate"><option value="html">网页</option><option value="pdf">PDF</option></select></label>
      <label v-if="form.file_format === 'pdf'" class="field">PDF 总页数<input v-model.number="form.page_count" type="number" min="1" max="5000" required></label>
      <label v-if="earlierVersions.length" class="field">替代的先前版本<select v-model="form.replaces"><option :value="null">未登记替代关系</option><option v-for="item in earlierVersions" :key="item.id" :value="item.id">{{ item.title }} · {{ item.edition }}</option></select></label>
      <label class="field">关键词<input v-model.trim="form.keywords" maxlength="180"></label>
      <label class="field full-width">适用范围<textarea v-model.trim="form.applicability" maxlength="700" rows="2"></textarea></label>
      <label class="field full-width">许可依据、使用限制及备注<textarea v-model.trim="form.use_note" maxlength="700" rows="2" :required="form.excerpt_permission"></textarea></label>
      <label v-if="form.origin !== 'ai_simulation'" class="plan-cloud full-width"><input v-model="form.excerpt_permission" type="checkbox"> 已确认允许在本地记录必要的原文节选</label>
    </div>
    <footer class="form-actions"><button class="button primary" type="submit" :disabled="busy">保存登记</button></footer>
  </form>

  <form class="panel knowledge-search plan-create" @submit.prevent="run(refresh)">
    <div class="knowledge-search-row">
      <label class="search-box grow"><span class="search-icon" aria-hidden="true"></span>
        <input v-model.trim="query" aria-label="搜索书目和案例" type="search" maxlength="120" placeholder="可搜标题、作者、ISBN、DOI 或教材年级">
      </label>
      <select v-model="filter" aria-label="类别"><option value="">全部类别</option><option v-for="(label, id) in kinds" :key="id" :value="id">{{ label }}</option></select>
      <button class="button primary" type="submit" :disabled="busy">搜索</button>
    </div>
  </form>
  <p v-if="!docs.length && !busy" class="muted">暂无匹配的登记资料。</p>
  <section v-else-if="docs.length" class="panel document-list" aria-label="匹配的资料">
    <a v-for="item in docs" :key="item.id" :href="`#/knowledge/documents/${item.id}`">
      <div><strong>{{ item.title }}</strong><small>{{ item.organization }} · {{ item.edition }}</small>
        <small v-if="item.kind === 'case'">{{ [item.source_profile?.reported_date, item.source_profile?.topic].filter(Boolean).join(' · ') }}</small>
      </div>
      <span class="status" :class="{pending: item.source_profile?.metadata_status !== 'verified'}">{{ status(item.source_profile) }}</span>
    </a>
  </section>
  <p v-if="more" class="muted">还有其他条目。请缩小搜索范围。</p>
</template>
