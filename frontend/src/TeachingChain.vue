<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, formatDate } from './api'
import KnowledgeCitation from './KnowledgeCitation.vue'
import { makeDraft, teachingKeys, teachingStatus, type ChainDraft, type EvidenceOption, type TeachingChain, type TeachingKey } from './teaching'

const chain = ref<TeachingChain | null>()
const draft = ref<ChainDraft>()
const options = ref<EvidenceOption[]>([])
const chosen = ref<Record<TeachingKey, number | ''>>({ goal: '', activity: '', assessment: '' })
const busy = ref(false)
const error = ref('')
const notice = ref('')
const controller = new AbortController()

async function act(run: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await run()
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function load() {
  return act(async () => {
    chain.value = await api<TeachingChain | null>('/teaching/example', { signal: controller.signal })
  })
}

function loadExample() {
  return act(async () => {
    chain.value = await api<TeachingChain>('/teaching/example', { method: 'POST' })
    notice.value = `示例课已载入并保存为版本 ${chain.value.version}。`
  })
}

function startEditing() {
  return act(async () => {
    if (!chain.value) return
    options.value = await api<EvidenceOption[]>('/teaching/evidence-options', { signal: controller.signal })
    draft.value = makeDraft(chain.value)
    chosen.value = { goal: '', activity: '', assessment: '' }
  })
}

function save() {
  return act(async () => {
    chain.value = await api<TeachingChain>('/teaching/example', { method: 'PUT', body: JSON.stringify(draft.value) })
    draft.value = undefined
    notice.value = `依据链已保存 · 版本 ${chain.value.version}`
  })
}

function cancel() {
  draft.value = undefined
  error.value = ''
}

function selectEvidence(key: TeachingKey) {
  if (!draft.value || !chosen.value[key]) return
  draft.value.nodes[key].links.push({ passage_id: chosen.value[key], reason: '' })
  chosen.value[key] = ''
}

function availableFor(key: TeachingKey) {
  const linked = draft.value?.nodes[key].links.map(link => link.passage_id) ?? []
  return options.value.filter(option => !linked.includes(option.passage.id))
}

function optionFor(key: TeachingKey, passageId: number) {
  return options.value.find(option => option.passage.id === passageId)
    ?? chain.value?.nodes[key].links.find(link => link.passage.id === passageId)
}

function goTo(key: TeachingKey) {
  const node = document.getElementById(`chain-${key}`)
  node?.scrollIntoView({ block: 'start' })
  node?.focus({ preventScroll: true })
}

onMounted(load)
onUnmounted(() => controller.abort())
</script>

<template>
  <header class="page-heading">
    <div>
      <h1 tabindex="-1">{{ chain?.title ?? '教学依据链' }}</h1>
      <p v-if="chain">{{ chain.scope }}</p>
      <p v-else>用课标原文核对教学目标、活动与评价。</p>
    </div>
    <div v-if="chain && !draft" class="chain-header-actions">
      <a class="button secondary" :href="`/api/teaching/example/export?version=${chain.version}`">导出依据链</a>
      <button class="button primary" type="button" :disabled="busy" @click="startEditing">编辑依据链</button>
    </div>
  </header>

  <p v-if="notice" class="message success" role="status">{{ notice }}</p>
  <p v-if="error && !draft" class="message error" role="alert">{{ error }}</p>
  <template v-if="!chain">
    <p v-if="busy" role="status">正在打开课例…</p>
    <button v-else-if="chain === undefined && error" type="button" class="button secondary" @click="load">重新读取</button>
    <section v-else class="panel empty-library" aria-label="示例课">
      <h2>小学语文示例课《夏日绝句》</h2>
      <p>使用知识库中已核验的第二学段课标摘录。</p>
      <button type="button" class="button primary example-load" @click="loadExample">载入《夏日绝句》</button>
      <a class="back-link" href="#/knowledge">前往知识检索</a>
    </section>
  </template>

  <form v-else-if="draft" class="chain-editor" @submit.prevent="save">
    <section class="panel record-form chain-wide" aria-label="编辑课例条件">
      <h2>课例条件</h2>
      <div class="form-grid chain-context-editor">
        <label class="field">教材记录（选填）<textarea v-model="draft.textbook_note" rows="2" maxlength="400" placeholder="可填写教材版次、单元和课文页码，留待核验"></textarea></label>
        <label class="field">学情记录（选填）<textarea v-model="draft.learner_note" rows="2" maxlength="400" placeholder="请填写不含学生姓名等身份信息的班级整体情况"></textarea></label>
      </div>
    </section>

    <section v-for="key in teachingKeys" :key="key" class="panel chain-card">
      <h2>{{ chain.nodes[key].label }}</h2>
      <label class="field chain-content-label">
        教学设计建议
        <textarea v-model="draft.nodes[key].content" required minlength="1" maxlength="1500" rows="3" :aria-label="`编辑${chain.nodes[key].label}`" @input="draft.nodes[key].confirm_alignment = false"></textarea>
      </label>
      <div v-for="(link, index) in draft.nodes[key].links" :key="link.passage_id" class="chain-edit-link">
        <div class="chain-link-title">
          <strong>{{ optionFor(key, link.passage_id)?.passage.section ?? '已保存的课标摘录' }}</strong>
          <button type="button" class="text-button" @click="draft.nodes[key].links.splice(index, 1); draft.nodes[key].confirm_alignment = false">移除关联</button>
        </div>
        <a v-if="optionFor(key, link.passage_id)" class="source-link" :href="optionFor(key, link.passage_id)?.passage.original_url" target="_blank" rel="noopener noreferrer">核对官方原文</a>
        <label class="field chain-reason">说明这条原文支持什么
          <textarea v-model="link.reason" required maxlength="300" rows="2" @input="draft.nodes[key].confirm_alignment = false"></textarea>
        </label>
      </div>
      <div v-if="draft.nodes[key].links.length < 6 && availableFor(key).length" class="chain-add-link">
        <select v-model="chosen[key]" :aria-label="`为${chain.nodes[key].label}选择课标摘录`">
          <option value="">选择已核验的课标摘录</option>
          <option v-for="item in availableFor(key)" :key="item.passage.id" :value="item.passage.id">
            {{ item.passage.section }}{{ item.passage.pdf_page ? ` · PDF 第 ${item.passage.pdf_page} 页` : '' }}
          </option>
        </select>
        <button type="button" class="button secondary" :disabled="chosen[key] === ''" @click="selectEvidence(key); draft.nodes[key].confirm_alignment = false">关联摘录</button>
      </div>
      <label v-if="draft.nodes[key].links.length" class="chain-confirm">
        <input v-model="draft.nodes[key].confirm_alignment" type="checkbox"> 我已对照原文复核这项设计与所关联的依据
      </label>
    </section>
    <p v-if="error" class="message error" role="alert">{{ error }}</p>
    <footer class="form-actions chain-save-actions">
      <button type="button" class="button secondary" :disabled="busy" @click="cancel">取消编辑</button>
      <button type="submit" class="button primary" :disabled="busy">{{ busy ? '正在保存…' : '保存依据链' }}</button>
    </footer>
  </form>

  <template v-else>
    <div class="chain-saved-meta"><span>已保存 · 版本 {{ chain.version }}</span><span>{{ formatDate(chain.saved_at) }}</span></div>

    <nav class="chain-flow" aria-label="教学依据链环节">
      <template v-for="(key, index) in teachingKeys" :key="key">
        <span v-if="index" class="chain-arrow" aria-hidden="true">→</span>
        <button type="button" @click="goTo(key)">{{ chain.nodes[key].label }}</button>
      </template>
    </nav>

    <section class="panel chain-context" aria-label="课例条件">
      <div>
        <h2>教材 <span class="status pending">{{ chain.textbook_note ? '教师记录待核验' : '缺少依据' }}</span></h2>
        <p>{{ chain.textbook_note || '尚未确认教材版次、单元和课文页码。' }}</p>
      </div>
      <div>
        <h2>学情 <span class="status" :class="{ pending: !chain.learner_note }">{{ chain.learner_note ? '教师提供' : '缺少依据' }}</span></h2>
        <p>{{ chain.learner_note || '暂无真实班级学情记录。' }}</p>
      </div>
    </section>

    <section v-for="key in teachingKeys" :id="`chain-${key}`" :key="key" tabindex="-1" class="panel chain-card" :aria-labelledby="`chain-title-${key}`">
      <header class="chain-node-header">
        <h2 :id="`chain-title-${key}`">{{ chain.nodes[key].label }}</h2>
        <span class="category">教学设计建议</span>
      </header>
      <p v-if="chain.nodes[key].depends_on.length" class="chain-dependency">衔接 {{ chain.nodes[key].depends_on.map(parent => chain!.nodes[parent].label).join('、') }}</p>
      <p class="chain-content">{{ chain.nodes[key].content }}</p>
      <ul v-if="chain.nodes[key].gaps.length" class="chain-gaps" aria-label="依据缺项与提示">
        <li v-for="gap in chain.nodes[key].gaps" :key="gap">{{ gap }}</li>
      </ul>
      <details v-for="link in chain.nodes[key].links" :key="link.passage.id" class="chain-citation">
        <summary>
          <span>{{ link.passage.pdf_page ? `课标依据 · PDF 第 ${link.passage.pdf_page} 页` : '课标依据 · 原文条款' }}</span>
          <span class="status" :class="{ pending: link.status !== 'verified' }">{{ teachingStatus[link.status] }}</span>
        </summary>
        <KnowledgeCitation :passage="link.passage" :document="link.document" :source-changed="link.status === 'changed'">
          <p class="chain-link-reason"><strong>关联说明</strong> {{ link.reason }}</p>
          <p v-if="link.latest_check_unavailable" class="citation-warning">最近一次检查未能访问官网。</p>
        </KnowledgeCitation>
      </details>
    </section>
  </template>
</template>
