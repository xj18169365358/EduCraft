<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, formatDateTime } from './api'
import { attachDraftGuard } from './draftGuard'
import type { PlanSummary, PlanVersion } from './planning'

type Field = { id: string; label: string; max?: number; url?: boolean; private?: boolean }
type Schema = { label: string; row_label: string; fields: Field[] }
type Summary = { id: string; kind: string; title: string; version: number; current_version: number; saved_at: string }
type Draft = { title: string; intro: string; rows: Record<string, string>[] }
type Aid = Summary & Draft & { lesson: { key: string; title: string; version: number } | null }
type AidCatalog = { items: Summary[]; catalog: Record<string, Schema> }

const props = defineProps<{ aidId: string }>()
const catalog = ref<ModeledCatalog>({})
type ModeledCatalog = AidCatalog['catalog']
const items = ref<Summary[]>([])
const plans = ref<PlanSummary[]>([])
const versions = ref<PlanVersion[]>([])
const lesson = ref('')
const filter = ref('')
const kind = ref('slides')
const title = ref('')
const aid = ref<Aid>()
const draft = ref<Draft>()
const error = ref('')
const loading = ref(true)
const working = ref(false)
const deleting = ref(false)
const deleteConfirmed = ref(false)
const dialog = ref<HTMLDialogElement>()
const at = ref(0)
const scores = ref<Record<number, string>>({})
const checking = ref(false)
const showShare = ref(false)
const share = ref({ category: 'resource', origin: 'original', purpose: '', permission: '', confirmed: false })
const controller = new AbortController()
const url = `/aids/${props.aidId}`
const schema = computed(() => catalog.value[aid.value?.kind ?? kind.value])
const historical = computed(() => aid.value && aid.value.version !== aid.value.current_version)
const dirty = computed(() => aid.value && draft.value && JSON.stringify(draft.value) !== JSON.stringify(editable(aid.value)))
const filtered = computed(() => items.value.filter(item => !filter.value || item.kind === filter.value))
const studentVersion = computed(() => aid.value && ['slides', 'assignment', 'activity', 'rubric', 'questionnaire', 'experiment'].includes(aid.value.kind))
const scoreTotal = computed(() => (draft.value?.rows ?? []).reduce((total, row, index) => total + Math.min(Number(row.points) || 0, Math.max(0, Number(scores.value[index]) || 0)), 0))
const maxTotal = computed(() => (draft.value?.rows ?? []).reduce((total, row) => total + (Number(row.points) || 0), 0))
const canShare = computed(() => aid.value && ['slides', 'assignment', 'activity', 'rubric', 'experiment', 'resource'].includes(aid.value.kind))

function editable(record: Aid): Draft {
  return { title: record.title, intro: record.intro, rows: record.rows.map(row => ({ ...row })) }
}

function setRecord(record: Aid) {
  aid.value = record
  draft.value = editable(record)
  scores.value = {}
  deleting.value = false
  deleteConfirmed.value = false
  showShare.value = false
}

async function run(work: () => Promise<void>) {
  if (working.value) return
  working.value = true
  error.value = ''
  try {
    await work()
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    working.value = false
  }
}

async function load() {
  loading.value = true
  await run(async () => {
    if (props.aidId) {
      const [library, record, history] = await Promise.all([
        api<AidCatalog>('/aids', { signal: controller.signal }),
        api<Aid>(url, { signal: controller.signal }),
        api<PlanVersion[]>(`${url}/versions`, { signal: controller.signal }),
      ])
      catalog.value = library.catalog
      versions.value = history
      setRecord(record)
    } else {
      const [library, savedPlans] = await Promise.all([
        api<AidCatalog>('/aids', { signal: controller.signal }),
        api<PlanSummary[]>('/planning', { signal: controller.signal }),
      ])
      items.value = library.items
      catalog.value = library.catalog
      plans.value = savedPlans.filter(plan => plan.current_version)
    }
  })
  loading.value = false
}

function create() {
  return run(async () => {
    const record = await api<Aid>('/aids', {
      method: 'POST', body: JSON.stringify({ kind: kind.value, title: title.value, lesson: lesson.value || null }),
      signal: controller.signal,
    })
    window.location.hash = `/aids/${record.id}`
  })
}

function save() {
  if (!aid.value || !draft.value || !dirty.value || historical.value) return
  const payload = JSON.stringify({ ...draft.value, base_version: aid.value.current_version })
  return run(async () => {
    const record = await api<Aid>(url, { method: 'PUT', body: payload, signal: controller.signal })
    setRecord(record)
    if (!versions.value.some(version => version.version === record.version)) {
      versions.value.unshift({ version: record.version, saved_at: record.saved_at })
    }
  })
}

function openVersion(event: Event) {
  const selected = (event.target as HTMLSelectElement).value
  return run(async () => { setRecord(await api<Aid>(`${url}?version=${selected}`, { signal: controller.signal })) })
}

function remove() {
  if (!aid.value || !deleteConfirmed.value || dirty.value || historical.value) return
  return run(async () => {
    await api(`${url}?version=${aid.value!.version}`, { method: 'DELETE', signal: controller.signal })
    window.location.hash = '/aids'
  })
}

function submitShare() {
  if (!aid.value || historical.value || dirty.value || !share.value.confirmed) return
  const payload = { ...share.value, aid_id: aid.value.id, version: aid.value.version }
  return run(async () => {
    const received = await api<{ id: string }>('/community', {
      method: 'POST', signal: controller.signal, body: JSON.stringify(payload),
    })
    window.location.hash = `/community/${received.id}`
  })
}

function step(delta: number) {
  if (draft.value) at.value = Math.max(0, Math.min(draft.value.rows.length - 1, at.value + delta))
}

function handlePresentation(event: KeyboardEvent) {
  if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
    event.preventDefault()
    step(event.key === 'ArrowRight' ? 1 : -1)
  }
}

function present() {
  at.value = 0
  dialog.value?.showModal()
}

attachDraftGuard(() => !!dirty.value)
onMounted(() => {
  void load()
})
onUnmounted(() => {
  controller.abort()
})
</script>

<template>
  <a v-if="aidId" class="back-link" href="#/aids"><span aria-hidden="true">←</span> 返回教学工具</a>
  <header class="page-heading narrow-heading">
    <div>
      <h1 tabindex="-1">{{ aidId ? aid?.title || '教学材料' : '教学工具' }}</h1>
      <p v-if="aid">{{ schema?.label }} · {{ historical ? '历史版本' : '保存版本' }} {{ aid.version }}</p>
      <p v-else-if="!aidId">为课堂准备材料，也可以从已保存的教案带入内容。</p>
    </div>
    <a v-if="!aidId" class="button secondary" href="#/materials">私有资料</a>
    <div v-if="aid && draft" class="chain-header-actions">
      <button v-if="aid.kind === 'slides'" class="button secondary" type="button" :disabled="!draft.rows.length" @click="present">开始放映</button>
      <template v-if="!dirty && !working">
        <a class="button secondary" :href="`/api${url}/export/teacher?version=${aid.version}`">导出教师版</a>
        <a v-if="studentVersion" class="button secondary" :href="`/api${url}/export/student?version=${aid.version}`">导出学生版</a>
      </template>
      <button v-if="!historical" form="aid-edit" class="button primary" type="submit" :disabled="!dirty || working">保存材料</button>
    </div>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <p v-if="loading" role="status">正在读取教学工具…</p>
  <button v-else-if="error && aidId && !aid" type="button" class="button secondary" @click="load">重试</button>

  <template v-if="!aidId && !loading">
    <form class="panel chain-card plan-create" @submit.prevent="create">
      <h2>新建教学材料</h2>
      <div class="form-grid plan-fields">
        <label class="field">材料类型<select v-model="kind"><option v-for="(item, id) in catalog" :key="id" :value="id">{{ item.label }}</option></select></label>
        <label class="field">关联已保存教案<select v-model="lesson"><option value="">从空白练习模板开始</option><option v-for="plan in plans" :key="plan.key" :value="plan.key">{{ plan.title }} · 版本 {{ plan.current_version }}</option></select></label>
        <label class="field full-width">材料名称<input v-model.trim="title" required maxlength="120"></label>
      </div>
      <footer class="form-actions"><button class="button primary" type="submit" :disabled="working || !title || !schema">创建材料</button></footer>
    </form>
    <section class="plan-list">
      <header class="excerpt-heading">
        <h2>我的教学材料</h2>
        <label class="field">筛选类型<select v-model="filter"><option value="">全部类型</option><option v-for="(item, id) in catalog" :key="id" :value="id">{{ item.label }}</option></select></label>
      </header>
      <p v-if="!filtered.length" class="muted">这里还没有匹配的教学材料。</p>
      <ul v-else class="panel plan-list-items">
        <li v-for="item in filtered" :key="item.id">
          <a :href="`#/aids/${item.id}`">{{ item.title }}</a>
          <span class="muted">{{ catalog[item.kind]?.label }} · 版本 {{ item.version }}</span>
        </li>
      </ul>
    </section>
  </template>

  <template v-if="aid && draft && schema">
    <div class="plan-status">
      <p role="status">{{ dirty ? '有修改待保存' : historical ? '正在查看旧版本' : `已保存于 ${formatDateTime(aid.saved_at)}` }}</p>
      <label>查看版本 <select :value="aid.version" :disabled="dirty || working" @change="openVersion">
        <option v-for="item in versions" :key="item.version" :value="item.version">版本 {{ item.version }}</option>
      </select></label>
    </div>
    <p v-if="aid.lesson" class="muted">来源教案 <a :href="`#/planning/${aid.lesson.key}`">{{ aid.lesson.title }}</a> · 保存版本 {{ aid.lesson.version }}</p>
    <p v-if="studentVersion" class="muted">学生版包含标题和正文。标为教师专用的字段只在教师版中导出。分享前请确认正文无个人信息。</p>
    <form id="aid-edit" class="panel chain-card" @submit.prevent="save">
      <fieldset class="aid-fields" :disabled="working || !!historical">
        <label class="field">名称<input v-model.trim="draft.title" required maxlength="120"></label>
        <label class="field">使用说明<textarea v-model="draft.intro" rows="2" maxlength="2000"></textarea></label>
        <fieldset v-for="(row, index) in draft.rows" :key="index" class="plan-step">
          <legend>{{ schema.row_label }} {{ index + 1 }}</legend>
          <div class="form-grid plan-fields">
            <label v-for="field in schema.fields" :key="field.id" class="field" :class="{ 'full-width': field.id === 'body' }">
              {{ field.label }}{{ field.private ? '（教师专用）' : '' }}
              <input v-if="field.max" :value="row[field.id]" type="number" min="1" :max="field.max" step="1" @input="row[field.id] = ($event.target as HTMLInputElement).value">
              <input v-else-if="field.id === 'title' || field.url" v-model="row[field.id]" :type="field.url ? 'url' : 'text'" maxlength="2000">
              <textarea v-else v-model="row[field.id]" rows="2" maxlength="2000"></textarea>
            </label>
          </div>
          <button class="text-button" type="button" @click="draft.rows.splice(index, 1); scores = {}">移除{{ schema.row_label }}</button>
        </fieldset>
        <button v-if="draft.rows.length < 36" class="button secondary" type="button" @click="draft.rows.push({})">添加{{ schema.row_label }}</button>
      </fieldset>
    </form>
    <section v-if="aid.kind === 'rubric' && draft.rows.length" class="panel chain-card aid-extra">
      <h2>试评一份匿名作品</h2>
      <button class="button secondary" type="button" :aria-expanded="checking" @click="checking = !checking">试评量规</button>
      <div v-if="checking" class="form-grid plan-fields">
        <label v-for="(row, index) in draft.rows" :key="index" class="field">
          {{ row.title || `维度 ${index + 1}` }}（满分 {{ Number(row.points) || 0 }}）
          <input v-model="scores[index]" type="number" min="0" :max="Number(row.points) || 0" step="1">
        </label>
        <p class="full-width" role="status">合计 {{ scoreTotal }} / {{ maxTotal }} 分。本次试评不写入材料。</p>
      </div>
    </section>
    <footer v-if="!historical" class="aid-extra">
      <button v-if="canShare" type="button" class="button secondary" :disabled="dirty || working" :aria-expanded="showShare" @click="showShare = !showShare">提交工作区共享</button>
      <button class="text-button" type="button" :disabled="dirty || working" :aria-expanded="deleting" @click="deleting = !deleting">删除材料</button>
      <form v-if="showShare && !dirty" class="plan-preview" @submit.prevent="submitShare">
        <p>提交的是当前保存版本。审核通过后，此工作区成员可以下载；标记为教师专用的字段不会带入。</p>
        <div class="form-grid plan-fields">
          <label class="field">共享类别<select v-model="share.category"><option value="resource">课堂资源</option><option v-if="aid.kind === 'activity' || aid.kind === 'experiment'" value="case">教学案例</option></select></label>
          <label class="field">内容来源<select v-model="share.origin"><option value="original">原创设计</option><option value="classroom">课堂实践记录</option><option value="ai_simulation">AI 模拟案例</option></select></label>
          <label class="field full-width">适用场景<textarea v-model.trim="share.purpose" rows="2" maxlength="500" required></textarea></label>
          <label class="field full-width">许可说明<textarea v-model.trim="share.permission" rows="2" maxlength="300" required></textarea></label>
          <label class="plan-cloud full-width"><input v-model="share.confirmed" type="checkbox" required> 我已审核将共享的正文、去除个人信息，并确认可在工作区内分享</label>
        </div>
        <footer class="form-actions"><button class="button primary" type="submit" :disabled="!share.confirmed || working">提交审核</button></footer>
      </form>
      <div v-if="deleting" class="plan-preview">
        <label class="plan-cloud"><input v-model="deleteConfirmed" type="checkbox"> 确认永久删除这份材料及其历史版本</label>
        <button class="button secondary" type="button" :disabled="!deleteConfirmed || working" @click="remove">确认删除</button>
      </div>
    </footer>
    <dialog v-if="aid.kind === 'slides'" ref="dialog" class="lesson-slide" @keydown="handlePresentation">
      <p class="muted">第 {{ at + 1 }} / {{ draft.rows.length }} 页</p>
      <h2>{{ draft.rows[at]?.title || aid.title }}</h2>
      <p class="slide-body">{{ draft.rows[at]?.body }}</p>
      <footer class="chain-header-actions">
        <button class="button secondary" type="button" :disabled="at === 0" @click="step(-1)">上一页</button>
        <button class="button primary" type="button" :disabled="at >= draft.rows.length - 1" @click="step(1)">下一页</button>
        <button class="button secondary" type="button" @click="dialog?.close()">退出放映</button>
      </footer>
    </dialog>
  </template>
</template>
