<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, formatDateTime } from './api'
import type { FeedCandidate } from './knowledge'

type Feed = { id: string; title: string; url: string; method: 'html' | 'rss' | 'api'; keyword: string; hours: number;
  next_check: string | null; last_check: string | null; last_success: string | null;
  status: 'unchecked' | 'running' | 'checked' | 'unavailable'; detail: string }
const statuses = { unchecked: '未检查', running: '检查中', checked: '已检查', unavailable: '暂未取回' } as const
const candidateLabels = { detected: '检测到链接', downloaded: '已取得原文', pending: '等待资料审核', indexed: '已入库' } as const
const intervals = { 0: '手动检查', 24: '每天', 168: '每周', 336: '每两周' } as const
defineProps<{ canReview: boolean }>()
const entry = ref({ title: '', url: '', method: 'html' as Feed['method'], keyword: '', hours: 0 })
const record = ref<{ feeds: Feed[]; candidates: FeedCandidate[] }>()
const error = ref('')
const busy = ref(false)
const open = ref(false)
const checkingId = ref('')
const note = ref('')
const confirmed = ref(false)
const controller = new AbortController()
const endpoint = '/knowledge/feeds'

async function read() {
  record.value = await api<{ feeds: Feed[]; candidates: FeedCandidate[] }>(endpoint, { signal: controller.signal })
}

async function run(action: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
    await read()
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function submit() {
  return run(async () => {
    await api(endpoint, { method: 'POST', body: JSON.stringify(entry.value), signal: controller.signal })
    entry.value = { title: '', url: '', method: 'html', keyword: '', hours: 0 }
    open.value = false
  })
}

function check(id: string) {
  return run(() => api(`${endpoint}/${id}/check`, { method: 'POST', signal: controller.signal }))
}

function schedule(id: string, event: Event) {
  const hours = Number((event.target as HTMLSelectElement).value)
  return run(() => api(`${endpoint}/${id}/schedule`, { method: 'PUT', body: JSON.stringify({ hours }), signal: controller.signal }))
}

function obtain(id: string) {
  return run(() => api(`${endpoint}/candidates/${id}/obtain`, { method: 'POST', signal: controller.signal }))
}

function approve(id: string) {
  return run(async () => {
    await api(`${endpoint}/candidates/${id}/approve`, {
      method: 'POST', body: JSON.stringify({ note: note.value, confirmed: confirmed.value }), signal: controller.signal,
    })
    checkingId.value = ''
  })
}

function fillExample() {
  open.value = true
  entry.value = { title: '义务教育课程方案和课程标准发布通知', url: 'https://www.gov.cn/zhengce/zhengceku/2022-04/21/content_5686535.htm',
    method: 'html', keyword: '课程标准', hours: 168 }
}

onMounted(() => run(async () => {}))
onUnmounted(() => controller.abort())
</script>

<template>
  <a class="back-link" href="#/knowledge"><span aria-hidden="true">←</span> 返回知识检索</a>
  <header class="page-heading">
    <div><h1 tabindex="-1">官方来源更新</h1><p>定期或手动检查政府公告。候选资料需要审核后才能进入默认检索。</p></div>
    <button v-if="canReview" class="button primary" type="button" :aria-expanded="open" :disabled="busy" @click="open = !open">添加公告来源</button>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <p v-if="busy" role="status">正在读取或检查。联网取回官方原文可能需要几秒钟。</p>
  <form v-if="open && canReview" class="panel chain-card plan-create" @submit.prevent="submit">
    <h2>登记官方公告</h2>
    <div class="form-grid plan-fields">
      <label class="field full-width">来源名称<input v-model.trim="entry.title" required maxlength="120"></label>
      <label class="field full-width">公告原始地址<input v-model.trim="entry.url" type="url" required maxlength="2083"></label>
      <label class="field">访问方式<select v-model="entry.method"><option value="html">政府网页</option><option value="rss">RSS 或 Atom</option><option value="api">官方公告 API</option></select></label>
      <label class="field">标题关键词<input v-model.trim="entry.keyword" maxlength="100" :required="entry.method === 'html'"></label>
      <label class="field">检查频率<select v-model.number="entry.hours"><option v-for="(label, key) in intervals" :key="key" :value="Number(key)">{{ label }}</option></select></label>
    </div>
    <p class="muted">支持中国政府网和北京市政府网。RSS、Atom 或 JSON API 仅在你已有核实的官方地址时填入。</p>
    <footer class="form-actions"><button class="button secondary" type="button" :disabled="busy" @click="fillExample">填入已核对的公告</button><button class="button primary" type="submit" :disabled="busy">保存来源</button></footer>
  </form>

  <template v-if="record">
    <section class="plan-stack">
      <h2>监测来源</h2>
      <p v-if="!record.feeds.length" class="muted">尚未设置公告来源。</p>
      <article v-for="feed in record.feeds" :key="feed.id" class="panel chain-card">
        <h3><a :href="feed.url" target="_blank" rel="noopener noreferrer">{{ feed.title }}</a></h3>
        <p>{{ statuses[feed.status] }}<span v-if="feed.detail"> · {{ feed.detail }}</span></p>
        <p class="muted">最近检查 {{ feed.last_check ? formatDateTime(feed.last_check) : '暂无' }} · 最近成功 {{ feed.last_success ? formatDateTime(feed.last_success) : '暂无' }}<span v-if="feed.next_check && feed.hours"> · 下次计划 {{ formatDateTime(feed.next_check) }}</span></p>
        <div v-if="canReview" class="plan-tools">
          <label class="field">检查频率<select :value="feed.hours" :disabled="busy" @change="schedule(feed.id, $event)"><option v-for="(label, key) in intervals" :key="key" :value="Number(key)">{{ label }}</option></select></label>
          <button class="button secondary" type="button" :disabled="busy || feed.status === 'running'" @click="check(feed.id)">立即检查</button>
        </div>
      </article>
    </section>
    <section class="plan-stack aid-extra">
      <h2>最近发现的资料</h2>
      <p v-if="!record.candidates.length" class="muted">暂无候选资料。</p>
      <article v-for="item in record.candidates" :key="item.id" class="panel chain-card">
        <div class="excerpt-heading"><h3><a :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.title }}</a></h3><span class="status" :class="{pending: item.status !== 'indexed'}">{{ candidateLabels[item.status] }}</span></div>
        <p class="muted">检测时间 {{ formatDateTime(item.detected_at) }}<span v-if="item.downloaded_at"> · 取得原文 {{ formatDateTime(item.downloaded_at) }}</span></p>
        <p v-if="item.approved_at" class="muted">{{ item.approved_by }} · {{ formatDateTime(item.approved_at) }} · {{ item.note }}</p>
        <div class="chain-header-actions">
          <button v-if="canReview && item.status === 'detected'" class="button secondary" type="button" :disabled="busy" @click="obtain(item.id)">取回原文并记录指纹</button>
          <a v-if="canReview && item.status === 'downloaded'" class="button secondary" :href="`#/knowledge/catalog?candidate=${item.id}`">登记待核验资料</a>
          <a v-if="item.document_id" class="button secondary" :href="`#/knowledge/documents/${item.document_id}`">查看资料和摘录</a>
          <button v-if="canReview && item.status === 'pending'" class="button secondary" type="button" :disabled="busy"
            @click="checkingId = item.id; note = ''; confirmed = false">核对入库</button>
        </div>
        <form v-if="canReview && checkingId === item.id" class="plan-preview" @submit.prevent="approve(item.id)">
          <label class="field">审核记录<textarea v-model.trim="note" rows="2" required maxlength="300"></textarea></label>
          <label class="plan-cloud"><input v-model="confirmed" type="checkbox" required> 已复核版本、适用范围和已校对摘录</label>
          <button class="button primary" type="submit" :disabled="busy || !confirmed || !note">批准入库</button>
        </form>
      </article>
    </section>
  </template>
</template>
