<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, formatDateTime } from './api'

type Status = 'pending' | 'published' | 'returned' | 'withdrawn'
type Entry = {
  id: string; title: string; category: 'resource' | 'case'; origin: 'classroom' | 'original' | 'ai_simulation';
  purpose: string; status: Status; author: string; created_at: string; version: number; own?: boolean; permission?: string;
  events?: { actor: string; action: Status; note: string; created_at: string }[];
}
const props = defineProps<{ id: string; canReview: boolean }>()
const originLabels = { classroom: '课堂实践记录', original: '原创设计', ai_simulation: 'AI 模拟案例' } as const
const statusLabels = { pending: '待审核', published: '已共享', returned: '退回修改', withdrawn: '已撤回' } as const
const items = ref<Entry[]>([])
const detail = ref<Entry>()
const scope = ref<'published' | 'mine' | 'review'>('published')
const category = ref('')
const note = ref('')
const working = ref(false)
const error = ref('')
const controller = new AbortController()
const base = `/community/${props.id}`

async function run(action: () => Promise<void>) {
  if (working.value) return
  working.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  } finally {
    working.value = false
  }
}

function load() {
  return run(async () => {
    if (props.id) detail.value = await api<Entry>(base, { signal: controller.signal })
    else items.value = await api<Entry[]>(`/community?${new URLSearchParams({ view: scope.value, category: category.value })}`, { signal: controller.signal })
  })
}

function review(approve: boolean) {
  return run(async () => {
    await api(`${base}/review`, { method: 'POST', body: JSON.stringify({ approve, note: note.value }), signal: controller.signal })
    detail.value = await api<Entry>(base, { signal: controller.signal })
    note.value = ''
  })
}

function withdraw() {
  return run(async () => {
    await api(`${base}/withdraw`, { method: 'POST', signal: controller.signal })
    detail.value = await api<Entry>(base, { signal: controller.signal })
  })
}

onMounted(load)
onUnmounted(() => controller.abort())
</script>

<template>
  <a v-if="id" class="back-link" href="#/community"><span aria-hidden="true">←</span> 返回资源共享</a>
  <header class="page-heading">
    <div><h1 tabindex="-1">{{ id ? detail?.title || '共享材料' : '资源共享' }}</h1>
      <p>{{ id ? detail?.purpose : '查看此工作区成员分享的课堂资源与教学案例。可从教学工具提交材料。' }}</p>
    </div>
    <a v-if="detail" class="button secondary" :href="`/api${base}/download`">下载共享副本</a>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <p v-if="working" role="status">正在读取或保存…</p>

  <template v-if="!id">
    <div class="knowledge-tabs">
      <nav class="plan-tabs" aria-label="共享材料视图">
        <button type="button" :aria-pressed="scope === 'published'" :disabled="working" @click="scope = 'published'; load()">已共享</button>
        <button type="button" :aria-pressed="scope === 'mine'" :disabled="working" @click="scope = 'mine'; load()">我的提交</button>
        <button v-if="canReview" type="button" :aria-pressed="scope === 'review'" :disabled="working" @click="scope = 'review'; load()">审核队列</button>
      </nav>
      <label class="field">材料类别<select v-model="category" :disabled="working" @change="load"><option value="">全部类别</option><option value="resource">课堂资源</option><option value="case">教学案例</option></select></label>
    </div>
    <p v-if="!working && !items.length" class="muted">这里还没有匹配的共享材料。</p>
    <section v-if="items.length" class="panel document-list" aria-label="共享材料">
      <a v-for="item in items" :key="item.id" :href="`#/community/${item.id}`">
        <div><strong>{{ item.title }}</strong><small>{{ item.category === 'case' ? '教学案例' : '课堂资源' }} · {{ originLabels[item.origin] }} · {{ item.author }}</small></div>
        <span class="status" :class="{pending: item.status !== 'published'}">{{ statusLabels[item.status] }}</span>
      </a>
    </section>
  </template>

  <template v-if="detail">
    <section class="panel chain-card">
      <p>{{ statusLabels[detail.status] }} · {{ originLabels[detail.origin] }} · 材料版本 {{ detail.version }}</p>
      <p class="muted">提交人 {{ detail.author }} · {{ formatDateTime(detail.created_at) }}</p>
      <p v-if="detail.permission">许可说明 {{ detail.permission }}</p>
      <div v-if="detail.events?.length">
        <h2>审核记录</h2>
        <ul><li v-for="(event, index) in detail.events" :key="index">{{ statusLabels[event.action] }} · {{ event.actor }} · {{ formatDateTime(event.created_at) }}<p v-if="event.note">{{ event.note }}</p></li></ul>
      </div>
      <div v-if="canReview && !detail.own && detail.status === 'pending'" class="plan-preview">
        <label class="field">审核说明<textarea v-model.trim="note" maxlength="400" rows="2"></textarea></label>
        <div class="chain-header-actions">
          <button class="button primary" type="button" :disabled="!note || working" @click="review(true)">批准工作区共享</button>
          <button class="button secondary" type="button" :disabled="!note || working" @click="review(false)">退回</button>
        </div>
      </div>
      <button v-if="(detail.own || canReview) && ['pending', 'published'].includes(detail.status)" class="text-button aid-extra" type="button" :disabled="working" @click="withdraw">撤回共享</button>
    </section>
  </template>
</template>
