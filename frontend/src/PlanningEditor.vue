<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, errorMessage, formatDate } from './api'
import KnowledgeCitation from './KnowledgeCitation.vue'
import { attachDraftGuard } from './draftGuard'
import { policyStatuses, trustStatuses, type KnowledgeDocument } from './knowledge'
import type { MaterialsResponse, PrivateMaterial } from './materials'
import PlanEvidencePicker from './PlanEvidencePicker.vue'
import { teachingStatus } from './teaching'
import { activityFields, comparePlan, pathLabels, planSections, planSubjects, schoolSystems, type PathPreview, type PlanData, type PlanKey,
  type DraftPath, type PathSuggestions, type PlanSuggestion, type PlanVersion, type PlanView, type Section } from './planning'

const props = defineProps<{ planKey: PlanKey; queryString: string }>()
const query = new URLSearchParams(props.queryString)
const initialGoal = Number(query.get('goal')) || 1
const goalSection = ref<HTMLElement>()
const quickSections = { goals: '目标与评价', class: '学情', design: '教学设计', process: '教学过程', sources: '关联原文' }
function jumpToSection(name: string) {
  const heading = document.getElementById('plan-' + name)
  heading?.focus({ preventScroll: true })
  heading?.scrollIntoView({ block: 'start' })
}
const url = `/planning/${props.planKey}`
const saved = ref<PlanView>()
const draft = ref<PlanData>()
const panel = ref<'draft' | 'quality' | 'history'>(query.get('view') === 'quality' ? 'quality' : 'draft')
const dirty = computed(() => !!draft.value && JSON.stringify(draft.value) !== JSON.stringify(saved.value?.data))
const autoSave = ref(true)
const saving = ref(false)
const loading = ref(true)
const error = ref('')
const note = ref('')
const refreshEvidence = ref(false)
const materials = ref('')
const materialId = ref<string | null>(null)
const showSavedMaterials = ref(false)
const savedMaterials = ref<PrivateMaterial[]>([])
const previewPath = ref<PathPreview>()
const previewGoals = ref<PathPreview>()
const goalSources = computed(() => {
  const plan = saved.value
  const selected = new Set(draft.value?.citations.map(c => c.passage_id))
  const seen = new Set<number>()
  return (plan?.evidence.references ?? []).filter(ref => {
    const id = ref.passage.id
    if (seen.has(id) || ((plan?.custom || ref.supplement) && !selected.has(id))) return false
    seen.add(id)
    return true
  })
})
const goalDetails = computed(() => {
  const plan = saved.value
  if (!plan) return []
  const rows = plan.goal_example?.rows ?? plan.data.alignments
  const checks = plan.goal_example?.checks ?? plan.evidence.goal_checks
  return rows.map((row, index) => {
    const check = checks[index]!
    return { row, warnings: check.warnings, refs: check.references.map(i => plan.evidence.references[i]!) }
  })
})
const generatedPaths = ref<PathSuggestions>()
const pathHeading = ref<HTMLElement>()
const generatingPaths = ref(false)
const chosenPath = ref('')
const target = ref<Section>('goals')
const suggestion = ref<(PlanSuggestion & { section: Section; textbookVersion?: number })>()
const modelMode = ref(false)
const cloud = ref(false)
const key = ref('')
const provider = ref('disabled')
const second = ref('disabled')
const reviewKey = ref('')
const collaborate = ref(false)
const localContext = ref(false)
const vault = ref<string[]>([])
const cloudCall = computed(() => provider.value !== 'ollama' || (collaborate.value && second.value !== 'ollama'))
const submitModel = computed(() => {
  if (provider.value === 'disabled' || (cloudCall.value && !cloud.value)) return false
  const firstReady = provider.value === 'ollama' || !!key.value.trim() || vault.value.includes(provider.value)
  const secondReady = !collaborate.value || second.value === 'ollama' || second.value === provider.value ||
    !!reviewKey.value.trim() || vault.value.includes(second.value)
  return firstReady && secondReady
})
const textbookReady = computed(() => saved.value?.data.textbook_confirmed && !!saved.value.data.material_excerpt)
const textbookAnalysis = computed(() => target.value === 'textbook_analysis')
const canDraftSection = computed(() => submitModel.value && (!textbookAnalysis.value ||
  (!dirty.value && textbookReady.value && !cloudCall.value && localContext.value)))
const deleting = ref(false)
const confirmedDelete = ref(false)
const working = ref(false)
const versions = ref<PlanVersion[]>([])
const compareVersion = ref<number>()
const comparison = ref<PlanView>()
const textbooks = ref<KnowledgeDocument[]>([])
const bookError = ref('')
let bookLookup: AbortController | undefined
function reviewSummary(plan: PlanView) {
  return plan.data.alignments.map((_, i) => {
    const record = plan.evidence.goal_reviews?.[i]
    if (record) return `第 ${i + 1} 项 · 版本 ${record.version} · ${formatDate(record.at)} 已复核`
    return plan.evidence.pending_goals?.includes(i) ? `第 ${i + 1} 项待重新核对` : ''
  }).filter(Boolean).join('\n')
}
const differences = computed(() => {
  if (!comparison.value || !saved.value) return []
  const changes = comparePlan(comparison.value.data, saved.value.data)
  const before = reviewSummary(comparison.value)
  const after = reviewSummary(saved.value)
  if (before !== after) changes.push({ label: '目标关联复核记录', before, after })
  return changes
})
const controller = new AbortController()
let timer: ReturnType<typeof setTimeout> | undefined

const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value))

async function load() {
  error.value = ''
  loading.value = true
  try {
    saved.value = await api<PlanView>(url, { signal: controller.signal })
    draft.value = clone(saved.value.data)
    chosenPath.value = saved.value.data.pathway
    if (query.has('goal') && panel.value === 'quality') {
      await nextTick()
      const section = goalSection.value
      const target = section?.querySelector<HTMLElement>('details[open]')
      if (section && target) {
        target.querySelector('summary')?.focus({ preventScroll: true })
        const height = target.getBoundingClientRect().bottom - section.getBoundingClientRect().top
        const destination = height <= window.innerHeight ? section : target
        destination.scrollIntoView({ block: 'start' })
      }
    }
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    loading.value = false
  }
}

async function save(automatic = false, confirmGoal?: number) {
  if (!saved.value || !draft.value || saving.value || (!dirty.value && !refreshEvidence.value && confirmGoal === undefined)) return
  clearTimeout(timer)
  const attempt = JSON.stringify(draft.value)
  saving.value = true
  error.value = ''
  note.value = ''
  try {
    const update = await api<PlanView>(url, { method: 'PUT', body: JSON.stringify({
      base_version: saved.value.version, data: JSON.parse(attempt), refresh_evidence: refreshEvidence.value, confirm_goal: confirmGoal,
    }), signal: controller.signal })
    saved.value = update
    if (JSON.stringify(draft.value) === attempt) draft.value = clone(update.data)
    refreshEvidence.value = false
    note.value = `${automatic ? '已自动保存' : '已保存'} · 版本 ${update.version}`
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    saving.value = false
    if (!error.value && dirty.value) queueSave()
  }
}

function queueSave() {
  clearTimeout(timer)
  if (autoSave.value && dirty.value && !saving.value) timer = setTimeout(() => void save(true), 2200)
}

watch(draft, queueSave, { deep: true })
watch(autoSave, queueSave)
watch(() => [draft.value?.grade, draft.value?.subject ?? saved.value?.subject_id], async ([grade, subject]) => {
  bookLookup?.abort()
  textbooks.value = []
  bookError.value = ''
  if (!grade || !subject) return
  const lookup = new AbortController()
  bookLookup = lookup
  try {
    const catalog = await api<{ documents: KnowledgeDocument[] }>(
      `/knowledge/catalog?${new URLSearchParams({ q: grade, kind: 'textbook' })}`, { signal: lookup.signal },
    )
    if (!lookup.signal.aborted) textbooks.value = catalog.documents.filter(item => item.subject === subject && item.source_profile?.metadata_status === 'verified')
  } catch (cause) {
    if (!lookup.signal.aborted) bookError.value = errorMessage(cause)
  }
})

async function openPanel(next: typeof panel.value) {
  panel.value = next
  if (next === 'quality' && saved.value && !dirty.value && !saving.value) {
    const base = saved.value.version
    await withWork(async () => {
      const latest = await api<PlanView>(url, { signal: controller.signal })
      if (dirty.value || saving.value || saved.value?.version !== base) return
      if (latest.version !== base) {
        draft.value = clone(latest.data)
        chosenPath.value = latest.data.pathway
        previewGoals.value = previewPath.value = undefined
        suggestion.value = generatedPaths.value = undefined
        note.value = `其他窗口已有更新。已载入版本 ${latest.version}。`
      }
      saved.value = latest
    })
  }
  if (next === 'history') {
    await withWork(async () => { versions.value = await api<PlanVersion[]>(`${url}/versions`, { signal: controller.signal }) })
  }
}

async function withWork(run: () => Promise<void>) {
  if (working.value) return
  working.value = true
  error.value = ''
  try {
    await run()
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    working.value = false
  }
}

function preview() {
  return withWork(async () => { previewPath.value = await api<PathPreview>(`${url}/paths/${chosenPath.value}`) })
}

function previewCurrentGoals() {
  const path = draft.value?.pathway
  if (!path) return
  return withWork(async () => { previewGoals.value = await api<PathPreview>(`${url}/paths/${path}`) })
}

async function saveExample() {
  if (!saved.value?.goal_example || !draft.value || dirty.value || saving.value || working.value) return
  draft.value.alignments = clone(saved.value.goal_example.rows)
  previewGoals.value = undefined
  await save()
}

function applyPath(withGoals = false) {
  if (!draft.value || !previewPath.value) return
  draft.value.activities = clone(previewPath.value.activities)
  draft.value.pathway = previewPath.value.id
  draft.value.activity_origin = ''
  draft.value.generated_path_note = ''
  if (withGoals) draft.value.alignments = clone(previewPath.value.alignments)
  else note.value = '保留了原有目标对应。请核对活动名称和评价任务。'
  previewGoals.value = undefined
  previewPath.value = undefined
}

function applyGeneratedPath(path: DraftPath) {
  if (!draft.value) return
  draft.value.activities = clone(path.activities)
  draft.value.pathway = ''
  draft.value.activity_origin = 'ai'
  previewGoals.value = undefined
  const scheduleNote = path.schedule_adjusted ? '\n系统按已保存的课时换算了各环节用时，需教师核对。' : ''
  draft.value.generated_path_note = `${path.title}\n${path.reason}${scheduleNote}`
  generatedPaths.value = undefined
  note.value = '已采用待审路径。请核对课时、目标、评价对应及原文关联。'
}

function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.item(0)
  input.value = ''
  if (!file) return
  materials.value = ''
  materialId.value = null
  return withWork(async () => {
    const data = await api<{ text: string }>(`${url}/material?${new URLSearchParams({ name: file.name })}`, { method: 'POST', body: file })
    materials.value = data.text
  })
}

function browseMaterials() {
  if (showSavedMaterials.value) {
    showSavedMaterials.value = false
    return
  }
  return withWork(async () => {
    const result = await api<MaterialsResponse>('/materials', { signal: controller.signal })
    savedMaterials.value = result.items
    showSavedMaterials.value = true
  })
}

function previewMaterial(item: PrivateMaterial) {
  return withWork(async () => {
    const record = await api<PrivateMaterial>(`/materials/${item.id}`, { signal: controller.signal })
    materials.value = record.excerpt ?? ''
    materialId.value = record.id
    if (!materials.value) error.value = '该原文件没有可自动提取的文字。请打开原件并手工填写必要节选。'
  })
}

function useMaterial() {
  if (!draft.value) return
  if (materials.value) draft.value.material_excerpt = materials.value
  draft.value.textbook_confirmed = false
  draft.value.material_file = materialId.value
  materials.value = ''
  materialId.value = null
  showSavedMaterials.value = false
}

function suggest(mode: 'offline' | 'model' | 'collaborate', output: 'paragraph' | 'paths' = 'paragraph') {
  const section = target.value
  const textbookVersion = section === 'textbook_analysis' && mode !== 'offline' ? saved.value?.version : undefined
  return withWork(async () => {
    generatingPaths.value = output === 'paths'
    try {
      const options = {
        method: 'POST', body: JSON.stringify({
          section, mode, output, base_version: saved.value?.version, api_key: key.value, reviewer_key: reviewKey.value, allow_cloud: cloud.value,
          include_local_context: !cloudCall.value && localContext.value,
        }),
      }
      if (output === 'paths') {
        generatedPaths.value = await api<PathSuggestions>(`${url}/suggestions`, options)
        await nextTick()
        pathHeading.value?.focus()
      } else suggestion.value = { ...await api<PlanSuggestion>(`${url}/suggestions`, options), section, textbookVersion }
    } finally {
      generatingPaths.value = false
      key.value = ''
      reviewKey.value = ''
    }
  })
}

function useSuggestion() {
  if (draft.value && suggestion.value) {
    if (suggestion.value.textbookVersion && (dirty.value || saved.value?.version !== suggestion.value.textbookVersion)) {
      error.value = '教案在生成后有变化。请核对教材与节选，保存后重新生成解读。'
      suggestion.value = undefined
      return
    }
    draft.value[suggestion.value.section] = suggestion.value.text
    draft.value.suggestion_origins[suggestion.value.section] = suggestion.value.origin
  }
  suggestion.value = undefined
}

function compare() {
  if (!compareVersion.value) return
  return withWork(async () => { comparison.value = await api<PlanView>(`${url}?version=${compareVersion.value}`) })
}

function modelPanel() {
  modelMode.value = !modelMode.value
  if (!modelMode.value) {
    key.value = ''
    reviewKey.value = ''
    cloud.value = false
    localContext.value = false
    collaborate.value = false
  } else {
    return withWork(async () => {
      const [writer, reviewer, keys] = await Promise.all([
        api<{ provider: string }>('/model-settings'), api<{ provider: string }>('/model-settings/reviewer'),
        api<{ providers: string[] }>('/model-settings/credentials'),
      ])
      provider.value = writer.provider
      second.value = reviewer.provider
      vault.value = keys.providers
    })
  }
}

function removePlan() {
  if (!saved.value || !confirmedDelete.value || dirty.value || saving.value) return
  return withWork(async () => {
    await api(`${url}?version=${saved.value!.version}`, { method: 'DELETE', signal: controller.signal })
    window.location.hash = '/planning'
  })
}

attachDraftGuard(() => dirty.value || saving.value)
onMounted(() => {
  void load()
})
onUnmounted(() => {
  clearTimeout(timer)
  controller.abort()
  bookLookup?.abort()
})
</script>

<template>
  <a class="back-link" href="#/planning"><span aria-hidden="true">←</span> 返回备课课例</a>
  <header class="page-heading narrow-heading">
    <div><h1 tabindex="-1">{{ draft?.title || '备课教案' }}</h1><p v-if="saved">{{ saved.subject }} · {{ saved.scope }}</p></div>
    <div v-if="saved" class="chain-header-actions">
      <template v-if="!dirty && !saving">
        <a class="button secondary" :href="`/api${url}/export/docx?version=${saved.version}`">导出 Word</a>
        <a class="button secondary" :href="`/api${url}/export/pdf?version=${saved.version}`">导出 PDF</a>
        <a v-if="panel === 'quality'" class="button secondary" :href="`/api${url}/export/html?version=${saved.version}`">导出依据链</a>
      </template>
      <button class="button primary" type="button" :disabled="saving || (!dirty && !refreshEvidence)" @click="save()">{{ saving ? '正在保存…' : '保存教案' }}</button>
    </div>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <button v-if="error && !saved" class="button secondary" type="button" @click="load">重新读取</button>
  <p v-if="loading" role="status">正在读取教案…</p>

  <template v-if="saved && draft">
    <div class="plan-status">
      <p role="status">{{ saving ? '正在保存…' : dirty ? '有修改待保存' : note || `已保存 · 版本 ${saved.version}` }}</p>
      <label><input v-model="autoSave" type="checkbox"> 自动保存</label>
    </div>
    <nav id="plan-top" class="plan-tabs" aria-label="备课视图" tabindex="-1">
      <button v-for="(label, view) in ({ draft: '编辑教案', quality: '质量与依据', history: '版本对比' } as const)" :key="view" type="button" :aria-pressed="panel === view" @click="openPanel(view)">{{ label }}</button>
    </nav>

    <div v-if="panel === 'draft'" class="plan-stack">
      <nav aria-label="跳转到教案段落" class="plan-jumps">
        <button v-for="(label, name) of quickSections" :key="name" type="button" @click="jumpToSection(name)">{{ label }}</button>
      </nav>
      <section class="panel chain-card">
        <h2>课例基本信息</h2>
        <div class="form-grid plan-fields">
          <label class="field full-width">课题<input v-model="draft.title" maxlength="120" required></label>
          <label class="field">年级<select v-model="draft.grade" @change="draft.textbook_confirmed = false"><option v-for="grade in saved.grades" :key="grade">{{ grade }}</option></select></label>
          <label v-if="saved.custom" class="field">学科<select v-model="draft.subject" @change="draft.textbook_confirmed = false"><option v-for="(label, id) in planSubjects" :key="id" :value="id">{{ label }}</option></select></label>
          <label class="field">学制<select v-model="draft.school_system" @change="draft.textbook_confirmed = false"><option v-for="(label, id) in schoolSystems" :key="id" :value="id">{{ label }}</option></select></label>
          <label class="field">适用地区<select v-model="draft.region"><option value="national">全国</option><option value="beijing">北京市</option><option value="other">其他地区</option></select></label>
          <label v-if="draft.region === 'other'" class="field">具体地区<input v-model.trim="draft.region_name" maxlength="200" placeholder="按资料登记填写省、市或区县"></label>
          <label class="field">课时（分钟）<input v-model.number="draft.duration" type="number" min="1" max="180"></label>
          <label class="field">课型<input v-model="draft.lesson_type" maxlength="200"></label>
          <label class="field">授课对象<input v-model="draft.audience" placeholder="例如：四年级一个班" maxlength="200"></label>
          <label class="field">教材及版本<input v-model="draft.textbook" maxlength="200" placeholder="填写实际书名、出版社和版次" @input="draft.textbook_confirmed = false"></label>
          <label class="field full-width">关联教材目录
            <select v-model="draft.textbook_ref" @change="draft.textbook_confirmed = false">
              <option :value="null">暂无关联</option>
              <option v-if="draft.textbook_ref && !textbooks.some(item => item.id === draft?.textbook_ref)" :value="draft.textbook_ref">当前目录条目待核对</option>
              <option v-for="item in textbooks" :key="item.id" :value="item.id">{{ item.title }} · {{ item.edition }}</option>
            </select>
            <span v-if="bookError" class="optional">{{ bookError }}</span>
            <span v-else-if="!textbooks.length" class="optional">可在书目与案例中登记并核对实际教材的版本。</span>
          </label>
          <label class="field">册次<input v-model="draft.volume" maxlength="200" @input="draft.textbook_confirmed = false"></label>
          <label class="field full-width">单元<input v-model="draft.unit" maxlength="200" @input="draft.textbook_confirmed = false"></label>
          <label class="field full-width">教材与资料节选<textarea v-model="draft.material_excerpt" rows="2" maxlength="4000" placeholder="可粘贴有权使用的必要段落" @input="draft.textbook_confirmed = false"></textarea>
            <span class="optional">更改节选后需重新确认版次。本机模型只读取前 1500 个字符。</span>
          </label>
          <label class="field full-width">载入有权使用的资料节选<input type="file" accept=".txt,.docx,.pdf" :disabled="working" @change="upload"><span class="optional">支持 TXT、DOCX、带文字的 PDF。只提取短节选，供你预览。</span></label>
          <label class="plan-cloud full-width"><input v-model="draft.textbook_confirmed" type="checkbox"
            :disabled="!draft.textbook.trim() || !draft.volume.trim() || !draft.unit.trim()"> 我已对照手中的教材确认版次、册次和单元</label>
        </div>
        <div class="plan-tools">
          <button class="button secondary" type="button" :disabled="working" :aria-expanded="showSavedMaterials" @click="browseMaterials">从私有资料选取</button>
          <a href="#/materials">管理私有资料</a>
        </div>
        <div v-if="draft.material_file" class="muted">
          已关联原文件
          <a v-if="saved.evidence.material_original?.id === draft.material_file && saved.evidence.material_original?.available"
            :href="`/api/materials/${draft.material_file}/download`">{{ saved.evidence.material_original.name }}</a>
          <span v-else-if="saved.evidence.material_original?.id === draft.material_file">{{ saved.evidence.material_original.name }}（原文件已移除）</span>
          <button class="text-button" type="button" @click="draft.material_file = null">解除文件关联</button>
        </div>
        <div v-if="showSavedMaterials" class="plan-preview">
          <p v-if="!savedMaterials.length" class="muted">尚未保存私有原文件。</p>
          <ul v-else class="plan-list-items">
            <li v-for="item in savedMaterials" :key="item.id">
              <strong>{{ item.name }}</strong><button class="button secondary" type="button" :disabled="working" @click="previewMaterial(item)">预览资料</button>
            </li>
          </ul>
        </div>
        <div v-if="materials || materialId" class="plan-preview">
          <p v-if="materials" class="material-preview">{{ materials }}</p>
          <button class="button secondary" type="button" @click="useMaterial">{{ materials ? '使用这段节选' : '关联原文件' }}</button>
        </div>
      </section>

      <section class="panel chain-card">
        <h2 id="plan-goals" tabindex="-1">目标与评价对应</h2>
        <p class="muted">每个目标对应一项活动、一个评价任务和具体判据。任务与判据由教师设计，需结合实际学情核对。</p>
        <template v-if="draft.pathway && !draft.alignments.length">
          <button type="button" class="button secondary" :disabled="working" @click="previewCurrentGoals">预览本路径的目标对应示例</button>
          <div v-if="previewGoals && previewGoals.id === draft.pathway" class="plan-preview">
            <p v-for="row in previewGoals.alignments" :key="row.goal">{{ row.goal }} · {{ row.activity }} · {{ row.task }} · {{ row.criterion }}</p>
            <button type="button" class="button secondary" @click="draft.alignments = clone(previewGoals.alignments); previewGoals = undefined">采用对应示例</button>
          </div>
        </template>
        <fieldset v-for="(row, index) in draft.alignments" :key="index" class="plan-step" :aria-label="`对应记录 ${index + 1}`">
          <div class="form-grid plan-fields">
            <label class="field">学习目标<input v-model="row.goal" maxlength="200"></label>
            <label class="field">对应活动<select v-model="row.activity">
              <option value="">待选择</option>
              <option v-if="row.activity && !draft.activities.some(step => step.name === row.activity)" :value="row.activity">{{ row.activity }}（待重新关联）</option>
              <option v-for="name in [...new Set(draft.activities.map(step => step.name).filter(Boolean))]" :key="name">{{ name }}</option>
            </select></label>
            <label class="field">评价任务或学生产出<textarea v-model="row.task" rows="2" maxlength="1600"></textarea></label>
            <label class="field">达成判据<textarea v-model="row.criterion" rows="2" maxlength="1600"></textarea></label>
            <details class="full-width chain-citation">
              <summary>选择本目标的原文依据 · 已选 {{ row.passage_ids.length }} 条</summary>
              <p v-if="!goalSources.length" class="muted">请先在「关联原文依据」中选择摘录并保存教案。</p>
              <label v-for="ref in goalSources" :key="ref.passage.id" class="plan-cloud">
                <input v-model="row.passage_ids" type="checkbox" :value="ref.passage.id"
                  :disabled="ref.status !== 'verified' && !row.passage_ids.includes(ref.passage.id)">
                {{ ref.document.title }} · {{ ref.passage.section }} {{ ref.passage.pdf_page ? '· PDF 第 ' + ref.passage.pdf_page + ' 页' : '' }}
                {{ ref.status !== 'verified' ? '（待复核）' : '' }}
              </label>
              <button v-for="id in row.passage_ids.filter(id => !goalSources.some(ref => ref.passage.id === id))" :key="id" type="button"
                class="text-button" @click="row.passage_ids = row.passage_ids.filter(entry => entry !== id)">移除已失联摘录 {{ id }}</button>
            </details>
          </div>
          <button class="text-button" type="button" @click="draft.alignments.splice(index, 1)">移除对应记录</button>
        </fieldset>
        <button v-if="draft.alignments.length < 12" class="button secondary" type="button" @click="draft.alignments.push({ goal: '', activity: '', task: '', criterion: '', passage_ids: [] })">添加对应记录</button>
      </section>

      <section class="panel chain-card">
        <h2 id="plan-class" tabindex="-1">班级真实学情</h2>
        <p class="muted">填写班级整体观察，使用匿名描述。</p>
        <div class="form-grid plan-fields">
          <label class="field">已有知识<textarea v-model="draft.prior_knowledge" rows="2" maxlength="1600"></textarea></label>
          <label class="field">学习经验与认知特点<textarea v-model="draft.learning_experience" rows="2" maxlength="1600"></textarea></label>
          <label class="field full-width">观察到的学习困难<textarea v-model="draft.observed_difficulties" rows="2" maxlength="1600"></textarea></label>
        </div>
      </section>

      <section class="panel chain-card">
        <h2 id="plan-design" tabindex="-1">教学设计</h2>
        <div class="form-grid plan-fields">
          <label v-for="(label, field) in planSections" :key="field" class="field full-width">{{ label }}<textarea v-model="draft[field]" rows="2" maxlength="1600"></textarea><span v-if="draft.suggestion_origins[field] === 'ai'" class="optional">{{ field === 'textbook_analysis' && !draft.textbook_confirmed ? '已有 AI 草稿。请重新核对实际教材后复核这段内容。' : '含 AI 辅助草稿，需教师复核' }}</span></label>
        </div>
        <div class="plan-tools">
          <label class="field">生成或替换某一段
            <select v-model="target"><option v-for="(label, field) in planSections" :key="field" :value="field">{{ label }}</option></select>
          </label>
          <button class="button secondary" type="button" :disabled="working" @click="suggest('offline')">查看离线参考</button>
          <button class="button secondary" type="button" :disabled="working" @click="modelPanel">{{ modelMode ? '收起 AI 建议' : 'AI 建议' }}</button>
        </div>
        <div v-if="modelMode" class="plan-preview">
          <p v-if="provider === 'disabled'">先在<a href="#/settings">模型设置</a>中选择模型。</p>
          <template v-else>
            <p>{{ saved.custom ? '默认使用学科、年级及关联的已核验公开摘录。' : '默认使用示例课题及已核验的公开官方摘录。' }}</p>
            <label v-if="second !== 'disabled'" class="plan-cloud"><input v-model="collaborate" type="checkbox" @change="cloud = false; localContext = false"> 交由第二模型复核</label>
            <label v-if="!cloudCall" class="plan-cloud"><input v-model="localContext" type="checkbox"> 在本机模型中加入已保存的教材节选、匿名整体学情和备课目标</label>
            <template v-if="provider !== 'ollama'">
              <label class="field">起草服务的 API 密钥<input v-model="key" type="password" maxlength="512" autocomplete="off"
                :placeholder="vault.includes(provider) ? '留空使用本机已保存的密钥' : '仅用于本次请求'"></label>
            </template>
            <label v-if="collaborate && second !== 'ollama' && second !== provider" class="field">复核服务的 API 密钥
              <input v-model="reviewKey" type="password" maxlength="512" autocomplete="off"
                :placeholder="vault.includes(second) ? '留空使用本机已保存的密钥' : '仅用于本次请求'">
            </label>
            <label v-if="cloudCall" class="plan-cloud"><input v-model="cloud" type="checkbox"> 同意向所选云模型发送公开内容{{ collaborate ? '和待复核的生成草稿' : '' }}</label>
            <p v-if="textbookAnalysis && (!textbookReady || dirty)" class="muted">生成具体教材解读前，请核对教材版次、补充有权使用的节选并保存。</p>
            <p v-else-if="textbookAnalysis && (cloudCall || !localContext)" class="muted">具体教材解读使用本机模型。请勾选使用已保存的教材节选。</p>
            <button class="button secondary" type="button" :disabled="working || !canDraftSection" @click="suggest(collaborate ? 'collaborate' : 'model')">生成待审草稿</button>
            <button class="button secondary" type="button" :disabled="working || !submitModel || dirty" @click="suggest(collaborate ? 'collaborate' : 'model', 'paths')">{{ generatingPaths ? '正在生成待审路径…' : '生成两条待审路径' }}</button>
            <p v-if="dirty" class="muted">生成路径基于已保存的教案。请先保存当前修改。</p>
          </template>
        </div>
        <div v-if="suggestion" class="plan-preview">
          <h3>{{ suggestion.label }} · {{ planSections[suggestion.section] }}</h3>
          <p v-if="suggestion.textbookVersion" class="citation-warning">已比对开头标出的词句。后面的解释、难点和追问仍需你核对，采用后将随教案导出。</p>
          <p style="white-space: pre-line">{{ suggestion.text }}</p>
          <template v-if="suggestion.review"><h4>第二模型复核意见</h4><p>{{ suggestion.review }}</p></template>
          <p v-if="suggestion.review_error" class="message error" role="status">{{ suggestion.review_error }}</p>
          <button class="button secondary" type="button" @click="useSuggestion">采用为当前段落</button>
          <button class="text-button" type="button" @click="suggestion = undefined">关闭预览</button>
        </div>
      </section>

      <section class="panel chain-card">
        <h2 id="plan-process" tabindex="-1">教学过程</h2>
        <div v-if="generatedPaths" class="plan-preview">
          <h3 ref="pathHeading" tabindex="-1">{{ generatedPaths.label }}</h3>
          <p>先比较在本班的实施条件。采用路径会替换当前教学过程，历史版本仍可查看。</p>
          <article v-for="path in generatedPaths.paths" :key="path.title" class="plan-step">
            <h4>{{ path.title }}</h4><p>{{ path.reason }}</p>
            <p v-if="path.schedule_adjusted" class="muted">环节用时已换算到当前课时，请核对。</p>
            <ol><li v-for="(step, index) in path.activities" :key="index">
              <strong>{{ step.name }}（{{ step.minutes }} 分钟）</strong>
              <p>{{ step.teacher }} {{ step.learner }}</p>
              <p class="muted">{{ step.outcome }} {{ step.risk }}</p>
            </li></ol>
            <button class="button secondary" type="button" @click="applyGeneratedPath(path)">采用这条待审路径</button>
          </article>
          <template v-if="generatedPaths.review"><h4>第二模型复核意见</h4><p class="optional">试教前参考，课堂表现由教师记录。</p><p>{{ generatedPaths.review }}</p></template>
          <p v-if="generatedPaths.review_error" class="message error" role="status">{{ generatedPaths.review_error }}</p>
          <button class="text-button" type="button" @click="generatedPaths = undefined">关闭路径预览</button>
        </div>
        <label v-if="draft.activity_origin === 'ai'" class="field">AI 路径的设计理由（需教师复核）
          <textarea v-model="draft.generated_path_note" rows="3" maxlength="1600"></textarea>
        </label>
        <div v-if="Object.keys(saved.paths).length" class="plan-tools">
          <label class="field">比较教学路径<select v-model="chosenPath"><option v-for="(description, id) in saved.paths" :key="id" :value="id">{{ pathLabels[id] }}</option></select></label>
          <button class="button secondary" type="button" :disabled="working || !chosenPath" @click="preview">预览路径</button>
        </div>
        <div v-if="previewPath" class="plan-preview">
          <p>{{ previewPath.description }}</p>
          <ul><li v-for="step in previewPath.activities" :key="step.name">{{ step.name }}（{{ step.minutes }} 分钟）{{ step.outcome }}</li></ul>
          <p v-for="row in previewPath.alignments" :key="row.goal">{{ row.goal }} · {{ row.activity }} · {{ row.criterion }}</p>
          <button class="button secondary" type="button" @click="applyPath(false)">仅替换教学过程</button>
          <button class="button secondary" type="button" @click="applyPath(true)">替换过程和目标对应记录</button>
          <button class="text-button" type="button" @click="previewPath = undefined">关闭预览</button>
        </div>
        <p class="muted plan-total">共 {{ draft.activities.reduce((total, step) => total + (Number(step.minutes) || 0), 0) }} / {{ draft.duration }} 分钟</p>
        <fieldset v-for="(step, index) in draft.activities" :key="index" class="plan-step">
          <legend>课堂环节 {{ index + 1 }}</legend>
          <div class="form-grid plan-fields">
            <label class="field">名称<input v-model="step.name" maxlength="200"></label>
            <label class="field">用时（分钟）<input v-model.number="step.minutes" type="number" min="1" max="180"></label>
            <label v-for="(label, field) in activityFields" :key="field" class="field">{{ label }}<textarea v-model="step[field]" rows="2" maxlength="1600"></textarea></label>
          </div>
          <button class="text-button" type="button" @click="draft.activities.splice(index, 1)">移除此环节</button>
        </fieldset>
        <button v-if="draft.activities.length < 12" class="button secondary" type="button" @click="draft.activities.push({name:'',minutes:5,teacher:'',learner:'',outcome:'',risk:''})">添加课堂环节</button>
      </section>

      <PlanEvidencePicker :choices="draft.citations" :references="saved.evidence.references" :starter="!saved.custom"
        :subject="draft.subject ?? saved.subject_id" :grade="draft.grade" :school-system="draft.school_system" :region="draft.region" :region-name="draft.region_name"
        @add="draft.citations.push($event)" @remove="draft.citations.splice($event, 1)" />

      <section class="panel chain-card">
        <label class="field">教师自定义检查要求<textarea v-model="draft.teacher_check" rows="2" maxlength="200"></textarea></label>
      </section>
      <footer class="form-actions">
        <button type="button" class="text-button" @click="jumpToSection('top')">返回备课视图</button>
        <button class="button primary" type="button" :disabled="saving || !dirty" @click="save()">保存教案</button>
      </footer>
    </div>

    <div v-else-if="panel === 'quality'" class="plan-stack">
      <p class="muted">规则检查依据已保存的版本 {{ saved.version }}。教学适切性由教师复核。</p>
      <p v-if="dirty" class="message error">请保存当前修改，再核对最新结果。</p>
      <section ref="goalSection" class="panel chain-card">
        <h2>逐项目标与评价</h2>
        <div v-if="saved.goal_example" class="plan-preview">
          <p>以下是示例，尚未加入教案。检查结果和导出文件仍以已保存的版本为准。</p>
          <button type="button" class="button secondary" :disabled="dirty || saving || working" @click="saveExample">采用示例并保存新版本</button>
        </div>
        <p v-else-if="!goalDetails.length" class="citation-warning">尚未建立逐项目标对应。请在「编辑教案」的「目标与评价对应」中添加记录。</p>
        <p v-else class="muted">展开目标，核对活动、判据和原文。任务与判据属于教学设计建议。</p>
        <details v-for="({ row, refs, warnings }, i) in goalDetails" :key="i" :open="i + 1 === initialGoal" class="chain-citation">
          <summary>{{ i + 1 }}. {{ row.goal || '学习目标待填写' }} <span class="status" :class="{ pending: warnings.length }">{{ warnings.length ? '待复核' : refs.length + ' 条原文' }}</span></summary>
          <p>课堂环节　{{ row.activity || '待选择' }}</p>
          <p>评价任务　{{ row.task || '待补充' }}</p>
          <p>达成判据　{{ row.criterion || '待补充' }}</p>
          <p v-for="warning in warnings" :key="warning" class="citation-warning">{{ warning }}</p>
          <KnowledgeCitation v-for="ref in refs" :key="ref.passage.id" :passage="ref.passage" :document="ref.document" :source-changed="ref.status === 'changed'">
            <p>{{ ref.reason }}</p>
            <p v-if="ref.status !== 'verified'" class="citation-warning">{{ teachingStatus[ref.status] }}</p>
          </KnowledgeCitation>
          <p v-if="saved.evidence.goal_reviews?.[i]" class="muted">目标关联复核记录 · 版本 {{ saved.evidence.goal_reviews[i].version }} · {{ formatDate(saved.evidence.goal_reviews[i].at) }}</p>
          <button v-if="saved.evidence.pending_goals?.includes(i) && warnings.length === 1" type="button"
            class="button secondary" :disabled="working || dirty || saving" @click="save(false, i)">已对照原文，确认此项目标关联</button>
        </details>
      </section>
      <div class="quality-grid">
        <article v-for="item in saved.quality" :key="item.dimension" class="panel quality-card">
          <header><h2>{{ item.dimension }}</h2><span class="status" :class="{pending:item.result !== '通过'}">{{ item.result }}</span></header>
          <p>{{ item.issue }}</p><p class="muted">{{ item.reason }}</p><p>{{ item.suggestion }}</p>
        </article>
      </div>
      <section class="panel chain-card">
        <h2>教学依据链</h2>
        <p v-if="saved.evidence.textbook"><a :href="`#/knowledge/documents/${saved.evidence.textbook.id}`">{{ saved.evidence.textbook.title }}</a> · {{ saved.evidence.textbook.edition }}</p>
        <details v-for="layer in saved.evidence.layers" :key="layer.label" class="chain-citation">
          <summary>{{ layer.label }} <span class="status" :class="{pending: layer.status !== '有原文关联'}">{{ layer.status }}</span></summary>
          <p v-if="layer.note">{{ layer.note }}</p>
          <p class="muted">{{ layer.action }}</p>
          <ul v-if="layer.references.length">
            <li v-for="index in layer.references" :key="index">
                <a :href="saved.evidence.references[index]?.passage.original_url" target="_blank" rel="noopener noreferrer">{{ saved.evidence.references[index]?.passage.section }}</a>
                <p>{{ saved.evidence.references[index]?.reason }}</p>
                <span v-if="saved.evidence.references[index]?.status !== 'verified'" class="citation-warning">原文关联待复核</span>
            </li>
          </ul>
        </details>
      </section>
      <header class="excerpt-heading"><h2>教学原文依据</h2><button v-if="!saved.custom" type="button" class="button secondary" :disabled="saving || dirty" @click="refreshEvidence = true; save()">更新依据并保存</button></header>
      <p v-for="gap in saved.evidence.gaps" :key="gap" class="citation-warning">{{ gap }}</p>
      <details v-for="(ref, index) in saved.evidence.references" :key="index" class="chain-citation panel plan-reference">
        <summary>{{ ref.use }} · {{ ref.passage.pdf_page ? `PDF 第 ${ref.passage.pdf_page} 页` : '条款' }} <span class="status" :class="{pending:ref.status !== 'verified'}">{{ ref.status === 'verified' && ref.document.kind !== 'curriculum' ? '原文关联已核对' : teachingStatus[ref.status] }}</span></summary>
        <KnowledgeCitation :passage="ref.passage" :document="ref.document" :source-changed="ref.status === 'changed'">
          <p v-if="ref.supplement" class="muted">教师补充关联</p>
          <p>{{ ref.reason }}</p>
          <p v-if="ref.policy_classification" class="muted">政策效力 · {{ policyStatuses[ref.policy_classification] }}</p>
          <p v-if="ref.trust_classification && ref.trust_classification !== 'accepted'" class="citation-warning">{{ trustStatuses[ref.trust_classification] }} · {{ ref.trust_note }}</p>
          <p v-if="ref.access === 'unavailable'" class="citation-warning">最近一次联网检查未能取得原文。</p>
        </KnowledgeCitation>
      </details>
    </div>

    <section v-else class="panel chain-card" aria-label="版本对比">
      <h2>版本对比</h2>
      <p class="muted">将一个旧版本与当前保存的版本 {{ saved.version }} 对照。</p>
      <div class="plan-tools">
        <label class="field">选择版本<select v-model.number="compareVersion"><option disabled :value="undefined">选择历史版本</option><option v-for="version in versions" :key="version.version" :value="version.version">版本 {{ version.version }} · {{ formatDate(version.saved_at) }}</option></select></label>
        <button class="button secondary" type="button" :disabled="working || !compareVersion" @click="compare">比较版本</button>
      </div>
      <template v-if="comparison">
        <p v-if="!differences.length" class="muted">两个版本的教案文字一致。</p>
        <article v-for="change in differences" :key="change.label" class="version-change">
          <h3>{{ change.label }}</h3>
          <div><section><h4>版本 {{ comparison.version }}</h4><p>{{ change.before || '尚未填写' }}</p></section><section><h4>版本 {{ saved.version }}</h4><p>{{ change.after || '尚未填写' }}</p></section></div>
        </article>
      </template>
    </section>
    <footer class="aid-extra">
      <button class="text-button" type="button" :disabled="dirty || saving || working" :aria-expanded="deleting"
        @click="deleting = !deleting; confirmedDelete = false">删除教案</button>
      <div v-if="deleting" class="plan-preview">
        <label class="plan-cloud"><input v-model="confirmedDelete" type="checkbox"> 确认删除这份教案及其保存版本</label>
        <button type="button" class="button secondary" :disabled="!confirmedDelete || dirty || working" @click="removePlan">确认删除教案</button>
      </div>
    </footer>
  </template>
</template>
