<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, errorMessage, formatDate, formatDateTime } from './api'
import KnowledgeCitation from './KnowledgeCitation.vue'
import { kinds, origins, policyStatuses, regions, stages, subjects, trustStatuses, type DocumentDetail, type KnowledgeCheck,
  type Passage, type PolicyReview, type SourceProfile, type TrustReview, type VersionComparison } from './knowledge'

const props = defineProps<{ id: string; selectedId: string | null; canReview: boolean }>()
const document = ref<DocumentDetail>()
const loadError = ref('')
const actionError = ref('')
const notice = ref('')
const busy = ref(false)
const reviewId = ref<number>()
const confirmed = ref(false)
const formOpen = ref(false)
const profileReview = ref('')
const reviewChanges = ref<VersionComparison>()
const comparedMetadata = ref(false)
const scanUrl = ref('')
const ocrText = ref('')
const ocrSelection = ref<HTMLTextAreaElement>()
const monitorHours = ref(0)
const policy = ref({ classification: 'pending' as PolicyReview['classification'], basis: '', basis_url: '' })
const trust = ref({ classification: 'pending' as TrustReview['classification'], note: '', basis_url: '' })
const newForm = () => ({ section: '', body: '', stage: 'all', pdf_page: null as number | null, print_page: '', anchor: '' })
const draft = ref(newForm())
const controller = new AbortController()
const base = `/knowledge/documents/${props.id}`
const profile = computed(() => document.value?.source_profile)
const canRecord = computed(() => !profile.value || (profile.value.metadata_status === 'verified' && profile.value.excerpt_permission))
const profileFields: Partial<Record<keyof SourceProfile, string>> = {
  author: '作者', reported_date: '发布或出版时间', implementation: '实施时间', identifier: 'ISBN / DOI',
  grade: '年级', school_system: '学制', volume: '册次', unit: '单元', topic: '课文或章节',
  method: '研究方法', applicability: '适用范围', use_note: '许可与备注',
}

async function focusPassage() {
  if (!props.selectedId) return
  await nextTick()
  const target = window.document.getElementById(`passage-${props.selectedId}`)
  target?.scrollIntoView({ block: 'nearest' })
  target?.focus({ preventScroll: true })
}

async function load() {
  loadError.value = ''
  try {
    document.value = await api<DocumentDetail>(base, { signal: controller.signal })
    monitorHours.value = document.value.monitor?.hours ?? 0
    if (!formOpen.value) draft.value.stage = document.value.source_profile?.stage ?? 'all'
    await focusPassage()
  } catch (cause) {
    if (!controller.signal.aborted) loadError.value = errorMessage(cause)
  }
}

async function action(run: () => Promise<void>) {
  if (!document.value || busy.value) return
  actionError.value = ''
  notice.value = ''
  busy.value = true
  try {
    await run()
  } catch (cause) {
    actionError.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function checkOriginal() {
  return action(async () => {
    const check = await api<KnowledgeCheck>(`${base}/check`, { method: 'POST' })
    await load()
    notice.value = check.detail
  })
}

function addExcerpt() {
  return action(async () => {
    const saved = await api<Passage>(`${base}/passages`, { method: 'POST', body: JSON.stringify(draft.value) })
    await load()
    draft.value = { ...newForm(), stage: profile.value?.stage ?? 'all' }
    formOpen.value = false
    clearScan()
    notice.value = saved.review_status === 'pending' ? '摘录已保存，等待对照原文核验。' : '这条摘录已在库中。'
  })
}

function clearScan() {
  if (scanUrl.value) URL.revokeObjectURL(scanUrl.value)
  scanUrl.value = ''
  ocrText.value = ''
}

function loadScan(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || busy.value) return
  clearScan()
  if (file.size > 6 * 1024 * 1024 || !['image/png', 'image/jpeg'].includes(file.type)) {
    actionError.value = '请选择不超过 6 MB 的 PNG 或 JPEG 单页图片。'
    return
  }
  scanUrl.value = URL.createObjectURL(file)
  return action(async () => {
    const result = await api<{ text: string }>(`${base}/ocr`, { method: 'POST', body: file, signal: controller.signal })
    ocrText.value = result.text
  })
}

function useScanSelection() {
  const field = ocrSelection.value
  const selected = field?.value.slice(field.selectionStart, field.selectionEnd).trim() ?? ''
  if (!selected || selected.length > 250) {
    actionError.value = '请在识别稿中选中 1 至 250 字的必要段落。'
    field?.focus()
    return
  }
  actionError.value = ''
  draft.value.body = selected
}

function saveSchedule() {
  return action(async () => {
    await api(`${base}/monitor`, { method: 'PUT', body: JSON.stringify({ hours: monitorHours.value }) })
    await load()
    notice.value = monitorHours.value ? '已保存来源检查频率。' : '已关闭此来源的定时检查。'
  })
}

function reviewPolicy() {
  return action(async () => {
    await api(`${base}/policy-review`, { method: 'POST', body: JSON.stringify(policy.value) })
    await load()
    policy.value.basis = ''
    policy.value.basis_url = ''
    notice.value = '已保存人工政策效力核验记录。'
  })
}

function reviewTrust() {
  return action(async () => {
    await api<TrustReview>(`${base}/trust-review`, { method: 'POST', body: JSON.stringify(trust.value) })
    await load()
    trust.value = { classification: 'pending', note: '', basis_url: '' }
    notice.value = '已保存资料可信度核验记录。'
  })
}

function reviewMetadata() {
  return action(async () => {
    await api(`/knowledge/catalog/${props.id}/review`, {
      method: 'POST', body: JSON.stringify({ compared_with_source: comparedMetadata.value, note: profileReview.value }),
    })
    await load()
    notice.value = '已记录书目信息核验。正文摘录需要逐条对照原文。'
  })
}

function compareVersions() {
  return action(async () => {
    reviewChanges.value = await api<VersionComparison>(`${base}/compare-version`, { signal: controller.signal })
  })
}

function showReview(id: number) {
  reviewId.value = id
  confirmed.value = false
}

function completeReview(id: number) {
  if (!confirmed.value) return
  return action(async () => {
    await api(`/knowledge/passages/${id}/verify`, { method: 'POST', body: JSON.stringify({ compared_with_original: true }) })
    await load()
    reviewId.value = undefined
    confirmed.value = false
    notice.value = '已记录人工核验。该摘录现在可在默认搜索中找到。'
  })
}

onMounted(load)
watch(() => props.selectedId, focusPassage)
onUnmounted(() => {
  controller.abort()
  clearScan()
})
</script>

<template>
  <a class="back-link" :href="profile ? '#/knowledge/catalog' : '#/knowledge/documents'"><span aria-hidden="true">←</span> {{ profile ? '返回书目与案例' : '返回入库资料' }}</a>
  <header class="page-heading narrow-heading">
    <div>
      <h1 tabindex="-1">{{ document?.title ?? '原文资料' }}</h1>
      <p v-if="document">{{ document.organization }} · {{ document.edition }}</p>
    </div>
  </header>
  <p v-if="loadError" class="message error" role="alert">{{ loadError }}</p>
  <button v-if="loadError" class="button secondary" type="button" @click="load">重新读取</button>
  <p v-else-if="!document" role="status">正在读取资料…</p>

  <template v-if="document">
    <section class="panel knowledge-document" aria-label="原文资料信息">
      <div class="document-facts">
        <span class="category">{{ kinds[document.kind] }}</span>
        <span class="category">{{ subjects[document.subject] }}</span>
        <span class="category">{{ profile?.region_note || regions[document.region] }}</span>
        <span v-if="profile" class="category">{{ origins[profile.origin] }}</span>
        <span v-if="document.page_count" class="muted">PDF 共 {{ document.page_count }} 页</span>
      </div>
      <p v-if="!profile || document.kind === 'policy' || document.kind === 'curriculum'">{{ document.effect_note }}</p>
      <p v-if="document.publication_pending" class="citation-warning">候选入库尚待审核员批准。</p>
      <dl v-if="document.official_facts" class="profile-details">
        <div v-if="document.official_facts.published"><dt>发布日期</dt><dd>{{ document.official_facts.published }}</dd></div>
        <div v-if="document.official_facts.formed"><dt>成文日期</dt><dd>{{ document.official_facts.formed }}</dd></div>
        <div v-if="document.official_facts.implementation"><dt>实施时间</dt><dd>{{ document.official_facts.implementation }}</dd></div>
        <div v-if="document.official_facts.identifier"><dt>文号</dt><dd>{{ document.official_facts.identifier }}</dd></div>
        <div v-if="document.official_facts.validity_checked"><dt>官方原页记录</dt><dd>{{ document.official_facts.validity_checked }}</dd></div>
      </dl>
      <template v-if="profile">
        <p>{{ profile.origin === 'ai_simulation' ? '模拟教学设计，课堂效果尚待试用。' : profile.metadata_status === 'verified' ? '书目信息已核对。' : '书目信息待核验。' }}</p>
        <dl class="profile-details">
          <template v-for="(label, key) in profileFields" :key="key">
            <div v-if="profile[key]"><dt>{{ document.id.startsWith('case-tiangong-') && key === 'author' ? '授课人' : document.kind === 'case' && key === 'topic' ? '活动主题' : label }}</dt><dd>{{ profile[key] }}</dd></div>
          </template>
        </dl>
        <p v-if="profile.replaces"><a :href="`#/knowledge/documents/${profile.replaces}`">查看替代的先前版本</a></p>
        <button v-if="profile.replaces" class="button secondary" type="button" :disabled="busy" @click="compareVersions">对照两版已核验摘录</button>
        <p v-if="profile.reviewer" class="muted">{{ profile.reviewer }}<span v-if="profile.reviewed_at"> · {{ formatDateTime(profile.reviewed_at) }}</span> · {{ profile.review_note }}</p>
        <form v-if="canReview && profile.metadata_status === 'pending' && profile.origin !== 'ai_simulation'" class="plan-preview" @submit.prevent="reviewMetadata">
          <label class="field">书目核验说明<textarea v-model.trim="profileReview" required maxlength="400" rows="2"></textarea></label>
          <label class="plan-cloud"><input v-model="comparedMetadata" type="checkbox" required> 已核对来源、版本与适用范围</label>
          <button class="button secondary" type="submit" :disabled="busy || !comparedMetadata || !profileReview">记录书目核验</button>
        </form>
      </template>
      <p v-if="document.source_changed" class="citation-warning">此前检测到原文变化，引用前请复核版本。</p>
      <p class="muted">入库 {{ formatDateTime(document.imported_at) }}<span v-if="document.last_check"> · 最近检查 {{ formatDateTime(document.last_check.checked_at) }}</span><span v-if="document.last_success"> · 最近取回原文 {{ formatDateTime(document.last_success.checked_at) }}</span></p>
      <p v-if="document.last_check">{{ document.last_check.detail }}</p>
      <div class="citation-actions">
        <a v-if="document.url" class="source-link" :href="document.url" target="_blank" rel="noopener noreferrer">{{ profile ? '打开原始出处' : '打开官方文件' }} <span aria-hidden="true">↗</span></a>
        <button v-if="canReview && document.baseline_sha256" class="button secondary" type="button" :disabled="busy" @click="checkOriginal">{{ busy ? '处理中…' : '检查原文更新' }}</button>
      </div>
      <details v-if="document.baseline_sha256" class="chain-citation">
        <summary>检查计划与历史</summary>
        <form v-if="canReview" class="plan-tools" @submit.prevent="saveSchedule">
          <label class="field">定时检查频率<select v-model.number="monitorHours"><option :value="0">关闭</option><option :value="24">每天</option><option :value="168">每周</option><option :value="336">每两周</option></select></label>
          <button class="button secondary" type="submit" :disabled="busy">保存频率</button>
        </form>
        <p class="muted" v-if="document.monitor">下次检查 {{ formatDateTime(document.monitor.next_check) }}，工作台运行时执行。</p>
        <p class="muted">入库指纹 <code>{{ document.baseline_sha256 }}</code></p>
        <ul v-if="document.checks?.length" class="check-history">
          <li v-for="(entry, index) in document.checks" :key="index">{{ formatDateTime(entry.checked_at) }} · {{ entry.detail }}<code v-if="entry.observed_sha256">{{ entry.observed_sha256 }}</code></li>
        </ul>
      </details>
      <details v-if="canReview || document.trust_history.length" class="chain-citation">
        <summary>资料可信度<span v-if="document.trust_history[0]"> · {{ trustStatuses[document.trust_history[0].classification] }}</span></summary>
        <ol v-if="document.trust_history.length" class="check-history">
          <li v-for="(entry, index) in document.trust_history" :key="index">
            {{ trustStatuses[entry.classification] }} · {{ entry.reviewer }} · {{ formatDateTime(entry.reviewed_at) }}
            <a :href="entry.basis_url" target="_blank" rel="noopener noreferrer">{{ entry.note }}</a>
          </li>
        </ol>
        <form v-if="canReview" class="form-grid plan-fields" @submit.prevent="reviewTrust">
          <label class="field">可信度结论<select v-model="trust.classification"><option v-for="(label, id) in trustStatuses" :key="id" :value="id">{{ label }}</option></select></label>
          <label class="field">核验出处<input v-model="trust.basis_url" type="url" required placeholder="https://"></label>
          <label class="field full-width">核验原因<textarea v-model.trim="trust.note" required maxlength="400" rows="2"></textarea></label>
          <div class="form-actions full-width"><button class="button secondary" type="submit" :disabled="busy">保存可信度结论</button></div>
        </form>
      </details>
      <details v-if="document.kind === 'policy' && (!profile || profile.metadata_status === 'verified')" class="chain-citation">
        <summary>政策效力核验 · {{ document.policy_review ? policyStatuses[document.policy_review.classification] : '待核验' }}</summary>
        <div v-if="document.policy_review" class="plan-preview">
          <p>{{ document.policy_review.basis }}</p>
          <a :href="document.policy_review.basis_url" target="_blank" rel="noopener noreferrer">效力依据原文</a>
          <p class="muted">{{ document.policy_review.reviewer }} · {{ formatDateTime(document.policy_review.reviewed_at) }}</p>
        </div>
        <ol v-if="document.policy_history.length > 1" class="check-history">
          <li v-for="(review, index) in document.policy_history.slice(1)" :key="index">
            {{ formatDateTime(review.reviewed_at) }} · {{ policyStatuses[review.classification] }} · {{ review.reviewer }}
            <a :href="review.basis_url" target="_blank" rel="noopener noreferrer">{{ review.basis }}</a>
          </li>
        </ol>
        <form v-if="canReview" class="form-grid plan-fields" @submit.prevent="reviewPolicy">
          <label class="field">人工核验结论<select v-model="policy.classification"><option v-for="(label, value) in policyStatuses" :key="value" :value="value">{{ label }}</option></select></label>
          <label class="field">政府网站依据<input v-model="policy.basis_url" type="url" required placeholder="https://"></label>
          <label class="field full-width">核验理由<textarea v-model="policy.basis" required maxlength="400" rows="2"></textarea></label>
          <div class="form-actions full-width"><button class="button secondary" type="submit" :disabled="busy">记录效力核验</button></div>
        </form>
      </details>
    </section>

    <section v-if="reviewChanges" class="panel chain-card">
      <h2>两版摘录对照</h2>
      <p class="muted">{{ reviewChanges.previous.edition }}有 {{ reviewChanges.previous_count }} 条已核验摘录。{{ reviewChanges.current.edition }}有 {{ reviewChanges.current_count }} 条。</p>
      <p v-if="!reviewChanges.differences.length">当前已核验摘录未发现文字差异。</p>
      <article v-for="item in reviewChanges.differences" :key="item.section" class="plan-preview">
        <h3>{{ item.section }}</h3>
        <div class="form-grid">
          <div><h4>先前版本</h4><p v-if="!item.before.length">该章节暂无已核验摘录。</p>
            <KnowledgeCitation v-for="entry in item.before" :key="entry.id" :passage="entry" :document="reviewChanges.previous" />
          </div>
          <div><h4>当前版本</h4><p v-if="!item.after.length">该章节暂无已核验摘录。</p>
            <KnowledgeCitation v-for="entry in item.after" :key="entry.id" :passage="entry" :document="reviewChanges.current" />
          </div>
        </div>
      </article>
    </section>

    <section class="knowledge-results" aria-label="本文件的摘录">
      <div class="excerpt-heading">
        <h2>本文件的摘录</h2>
        <button v-if="canRecord" type="button" class="button secondary" :aria-expanded="formOpen" :disabled="busy" @click="formOpen = !formOpen">{{ formOpen ? '收起表单' : '录入摘录' }}</button>
      </div>
      <p v-if="actionError" class="message error" role="alert">{{ actionError }}</p>
      <p v-if="notice" class="message success" role="status">{{ notice }}</p>
      <p v-if="profile && !canRecord && profile.origin !== 'ai_simulation'" class="muted">目前只登记书目信息。核对书目且确认节选使用权限后，才能录入正文。</p>
      <form v-if="canRecord && formOpen" class="panel record-form" @submit.prevent="addExcerpt">
        <p class="muted excerpt-guidance">可粘贴扫描件的转录文字。保存后先进入待核验，核对时请打开对应原页或条款。</p>
        <details class="chain-citation">
          <summary>识别扫描页</summary>
          <label class="field">选取单页图片<input type="file" accept="image/png,image/jpeg" :disabled="busy" @change="loadScan"><span class="optional">PNG 或 JPEG，最多 6 MB，使用本机 Windows 简体中文识别。</span></label>
          <p v-if="scanUrl && !ocrText && busy" role="status">正在识别扫描页…</p>
          <div v-if="scanUrl" class="form-grid plan-fields scan-preview">
            <figure><img :src="scanUrl" alt="用户选取的待校对扫描页"><figcaption class="muted">原页图像</figcaption></figure>
            <div v-if="ocrText">
              <label class="field">识别稿（待核验）<textarea ref="ocrSelection" v-model="ocrText" rows="10" maxlength="12000"></textarea></label>
              <button class="button secondary" type="button" @click="useScanSelection">将选中的文字用作摘录</button>
            </div>
          </div>
        </details>
        <div class="form-grid">
          <label class="field full-width">章节或条款<input v-model="draft.section" maxlength="180" required></label>
          <label class="field full-width">原文摘录<textarea v-model="draft.body" rows="3" maxlength="250" required></textarea></label>
          <label v-if="document.file_format === 'pdf'" class="field">
            PDF 页码<input v-model.number="draft.pdf_page" type="number" min="1" :max="document.page_count ?? undefined" required>
          </label>
          <label v-if="document.file_format === 'pdf'" class="field">
            印刷页码（选填）<input v-model="draft.print_page" maxlength="20">
          </label>
          <label v-else class="field">
            网页定位短语（选填）<input v-model="draft.anchor" maxlength="150" placeholder="留空时取摘录开头的文字">
          </label>
          <label class="field">适用学段
            <select v-model="draft.stage">
              <option v-for="(label, value) in stages" :key="value" :value="value" :disabled="!!profile && profile.stage !== 'all' && profile.stage !== value">{{ label }}</option>
            </select>
          </label>
        </div>
        <footer class="form-actions"><button class="button primary" type="submit" :disabled="busy">保存为待核验</button></footer>
      </form>

      <KnowledgeCitation v-for="passage in document.passages" :id="`passage-${passage.id}`" :key="passage.id" tabindex="-1"
                         :class="{ 'selected-citation': String(passage.id) === selectedId }" :passage="passage">
        <p v-if="passage.anchor && String(passage.id) === selectedId" class="review-meta">
          如果官网未自动跳到条款，在原文页按 Ctrl+F 查找「{{ passage.anchor }}」。
        </p>
        <p v-if="passage.reviewed_at" class="review-meta">{{ passage.reviewed_by }} · {{ formatDate(passage.reviewed_at) }}</p>
        <template v-else-if="canReview">
          <button v-if="reviewId !== passage.id" class="text-button" type="button" @click="showReview(passage.id)">核验这条摘录</button>
          <div v-else class="review-bar">
            <label><input v-model="confirmed" type="checkbox"> 我已对照原页或条款核对文字和位置</label>
            <button class="button primary" type="button" :disabled="!confirmed || busy || document.source_changed" @click="completeReview(passage.id)">确认核验</button>
          </div>
        </template>
      </KnowledgeCitation>
    </section>
  </template>
</template>
