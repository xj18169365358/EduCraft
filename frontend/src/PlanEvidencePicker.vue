<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { api, errorMessage } from './api'
import KnowledgeCitation from './KnowledgeCitation.vue'
import type { SearchResponse, SearchResult } from './knowledge'
import { citationUses, grades, type EvidenceChoice, type PlanData, type PlanReference, type PlanSubject } from './planning'

const props = defineProps<{ choices: EvidenceChoice[]; references: PlanReference[]; subject: PlanSubject | null; grade: string;
  schoolSystem: PlanData['school_system']; region: PlanData['region']; regionName: string }>()
const emit = defineEmits<{ add: [choice: EvidenceChoice]; remove: [index: number] }>()
const query = ref('')
const generic = ref(false)
const result = ref<SearchResponse>()
const selected = ref<SearchResult>()
const newlySelected = ref<Record<number, SearchResult>>({})
const use = ref<EvidenceChoice['use']>('goals')
const reason = ref('')
const error = ref('')
const loading = ref(false)
let controller: AbortController | undefined

function resetSearch() {
  controller?.abort()
  result.value = undefined
  selected.value = undefined
  loading.value = false
  error.value = ''
}
watch(() => [props.subject, props.grade, props.schoolSystem, props.region, props.regionName, generic.value], resetSearch)
onUnmounted(() => controller?.abort())

async function search() {
  resetSearch()
  const request = new AbortController()
  controller = request
  loading.value = true
  const stage = grades.indexOf(props.grade) < 6 && !(props.grade === '六年级' && props.schoolSystem === 'five-four') ? 'primary' : 'middle'
  const subject = generic.value ? 'general' : props.subject ?? 'general'
  try {
    result.value = await api<SearchResponse>(`/knowledge/search?${new URLSearchParams({
      q: query.value, stage, subject, status: 'verified',
    })}`, { signal: request.signal })
    result.value.results = result.value.results.filter(item => item.document.kind !== 'policy' || item.document.region === 'national' ||
      (item.document.region === props.region && (props.region !== 'other' || item.document.source_profile?.region_note === props.regionName)))
  } catch (cause) {
    if (!request.signal.aborted) error.value = errorMessage(cause)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

function attach() {
  const item = selected.value
  if (!item || !reason.value || props.choices.length >= 16) return
  if (props.choices.some(ref => ref.passage_id === item.id && ref.use === use.value)) {
    error.value = '这一环节已关联该摘录。'
    return
  }
  newlySelected.value[item.id] = item
  emit('add', { passage_id: item.id, use: use.value, reason: reason.value })
  reason.value = ''
  selected.value = undefined
  error.value = ''
}

function citationLabel(id: number) {
  const existing = props.references.find(ref => ref.passage.id === id)
  return existing?.passage.section ?? newlySelected.value[id]?.section ?? `摘录 ${id}`
}
</script>

<template>
  <section class="panel chain-card">
    <h2>关联原文依据</h2>
    <p class="muted">选择适用本学段和学科的已核验摘录，并写下它如何支持这一环节。</p>
    <ul v-if="choices.length" class="plan-list-items">
      <li v-for="(item, index) in choices" :key="`${item.passage_id}-${item.use}`">
        <div><strong>{{ citationUses[item.use] }} · {{ citationLabel(item.passage_id) }}</strong><p>{{ item.reason }}</p></div>
        <button class="text-button" type="button" :aria-label="`移除${citationUses[item.use]}的原文关联`" @click="emit('remove', index)">移除</button>
      </li>
    </ul>
    <form v-if="choices.length < 16" class="plan-tools" @submit.prevent="search">
      <label class="field">搜索依据<input v-model.trim="query" maxlength="120" placeholder="例如：方程"></label>
      <label class="plan-cloud"><input v-model="generic" type="checkbox"> 搜索通用资料</label>
      <button class="button secondary" type="submit" :disabled="loading">{{ loading ? '正在搜索…' : '搜索已核验摘录' }}</button>
    </form>
    <p v-if="error" class="message error" role="alert">{{ error }}</p>
    <template v-if="result">
      <p v-if="!result.results.length">没有匹配的已核验摘录。可以换词，或在<a href="#/knowledge">知识检索</a>中导入首批官方资料。</p>
      <ul v-else class="plan-list-items">
        <li v-for="item in result.results" :key="item.id">
          <div><strong>{{ item.section }}</strong><p class="muted">{{ item.document.title }} · {{ item.document.edition }}</p></div>
          <span v-if="item.source_changed" class="status pending">来源变化待复核</span>
          <button v-else class="button secondary" type="button" @click="selected = item; error = ''">选择摘录</button>
        </li>
      </ul>
      <p v-if="result.more" class="muted">还有其他匹配。缩小关键词范围可定位到具体条款。</p>
    </template>
    <form v-if="selected && choices.length < 16" class="plan-preview" @submit.prevent="attach">
      <KnowledgeCitation :passage="selected" :document="selected.document" />
      <div class="form-grid plan-fields">
        <label class="field">关联环节<select v-model="use"><option v-for="(label, id) in citationUses" :key="id" :value="id">{{ label }}</option></select></label>
        <label class="field full-width">关联理由<textarea v-model.trim="reason" rows="2" maxlength="400" required></textarea></label>
      </div>
      <footer class="form-actions"><button class="button primary" type="submit" :disabled="!reason">加入教案</button></footer>
    </form>
  </section>
</template>
