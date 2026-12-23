<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage } from './api'
import { grades, planSubjects, type PlanKey, type PlanSubject, type PlanSummary, type PlanView } from './planning'

const plans = ref<PlanSummary[]>([])
const error = ref('')
const loading = ref(true)
const creating = ref<PlanKey>()
const creatingCustom = ref(false)
const showForm = ref(false)
const title = ref('')
const grade = ref(grades[0]!)
const subject = ref<PlanSubject>('chinese')
const customPlans = computed(() => plans.value.filter(plan => plan.custom))
const examples = computed(() => plans.value.filter(plan => !plan.custom))
const controller = new AbortController()

async function load() {
  error.value = ''
  loading.value = true
  try {
    plans.value = await api<PlanSummary[]>('/planning', { signal: controller.signal })
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    loading.value = false
  }
}

async function create(key: PlanKey) {
  if (creating.value) return
  creating.value = key
  error.value = ''
  try {
    await api(`/planning/${key}`, { method: 'POST' })
    window.location.hash = `/planning/${key}`
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    creating.value = undefined
  }
}

async function createCustom() {
  if (creatingCustom.value) return
  creatingCustom.value = true
  error.value = ''
  try {
    const plan = await api<PlanView>('/planning', {
      method: 'POST', body: JSON.stringify({ title: title.value, grade: grade.value, subject: subject.value }),
      signal: controller.signal,
    })
    window.location.hash = `/planning/${plan.key}`
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    creatingCustom.value = false
  }
}

onMounted(load)
onUnmounted(() => controller.abort())
</script>

<template>
  <header class="page-heading">
    <div><h1 tabindex="-1">智能备课</h1><p>从课标依据出发，安排课堂流程并核对评价任务。</p></div>
    <button class="button primary" type="button" :aria-expanded="showForm" @click="showForm = !showForm">新建教案</button>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <form v-if="showForm" class="panel chain-card plan-create" @submit.prevent="createCustom">
    <h2>新建教案</h2>
    <div class="form-grid plan-fields">
      <label class="field full-width">课题<input v-model.trim="title" required maxlength="120"></label>
      <label class="field">学科<select v-model="subject"><option v-for="(label, id) in planSubjects" :key="id" :value="id">{{ label }}</option></select></label>
      <label class="field">年级<select v-model="grade"><option v-for="item in grades" :key="item">{{ item }}</option></select></label>
    </div>
    <footer class="form-actions"><button class="button primary" type="submit" :disabled="creatingCustom || !title">创建空白教案</button></footer>
  </form>
  <p v-if="loading" role="status">正在读取备课课例…</p>
  <button v-else-if="error && !plans.length" class="button secondary" type="button" @click="load">重新读取</button>
  <template v-else>
    <section v-if="customPlans.length" class="plan-list" aria-label="我的教案">
      <h2>我的教案</h2>
      <ul class="panel plan-list-items">
        <li v-for="plan in customPlans" :key="plan.key">
          <a :href="`#/planning/${plan.key}`">{{ plan.title }}</a>
          <span class="muted">{{ plan.subject }} · {{ plan.scope }} · 版本 {{ plan.current_version }}</span>
        </li>
      </ul>
    </section>
    <h2 class="plan-examples-title">示例课例</h2>
    <section class="planner-examples" aria-label="示例课例">
    <article v-for="plan in examples" :key="plan.key" class="panel planner-example">
      <span class="category">{{ plan.subject }}</span>
      <h2>{{ plan.title }}</h2>
      <p class="muted">{{ plan.scope }}</p>
      <footer>
        <a v-if="plan.current_version" class="button primary" :href="`#/planning/${plan.key}`">继续备课</a>
        <button v-else class="button primary" type="button" :disabled="!!creating" @click="create(plan.key)">
          {{ creating === plan.key ? '正在创建…' : '创建教案' }}
        </button>
        <a v-if="plan.current_version" :href="`#/planning/${plan.key}?view=quality`">查看目标与依据</a>
        <span v-if="plan.current_version" class="muted">已保存 · 版本 {{ plan.current_version }}</span>
      </footer>
    </article>
    </section>
  </template>
  <p v-if="error && plans.length"><a href="#/knowledge">前往知识检索导入或更新官方资料</a></p>
</template>
