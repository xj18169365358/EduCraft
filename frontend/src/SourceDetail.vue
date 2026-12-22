<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, formatDate, type Source, sourceKinds } from './api'

const props = defineProps<{ id: string; recentlySaved: boolean }>()
const source = ref<Source>()
const error = ref('')
const controller = new AbortController()

onMounted(async () => {
  try {
    source.value = await api<Source>(`/sources/${props.id}`, { signal: controller.signal })
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  }
})
onUnmounted(() => controller.abort())
</script>

<template>
  <a class="back-link" href="#/sources"><span aria-hidden="true">←</span> 返回来源列表</a>
  <header class="page-heading narrow-heading">
    <div>
      <h1 tabindex="-1">{{ source?.name ?? '来源详情' }}</h1>
      <p v-if="source">{{ source.organization }} · {{ sourceKinds[source.kind] }}</p>
    </div>
  </header>
  <p v-if="source && recentlySaved" class="message success" role="status">来源已保存到这台电脑。</p>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <p v-else-if="!source" role="status">正在读取来源…</p>
  <section v-else class="panel detail-panel" aria-label="来源详情">
    <h2>资料信息</h2>
    <dl class="detail-grid">
      <div><dt>发布机构</dt><dd>{{ source.organization }}</dd></div>
      <div><dt>资料类别</dt><dd>{{ sourceKinds[source.kind] }}</dd></div>
      <div><dt>核验状态</dt><dd><span class="status pending">{{ source.review_status === 'pending' ? '待核验' : '状态待确认' }}</span></dd></div>
      <div><dt>添加日期</dt><dd>{{ formatDate(source.created_at) }}</dd></div>
      <div class="full-width"><dt>原始网址</dt><dd><a class="source-link" :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.url }}</a></dd></div>
      <div v-if="source.notes" class="full-width"><dt>备注</dt><dd class="notes">{{ source.notes }}</dd></div>
    </dl>
  </section>
</template>
