<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, formatDateTime } from './api'
import type { MaterialsResponse, PrivateMaterial } from './materials'

const library = ref<MaterialsResponse>()
const selected = ref<PrivateMaterial>()
const upload = ref<File>()
const purpose = ref('')
const rights = ref(false)
const confirmRemoval = ref(false)
const busy = ref(false)
const notice = ref('')
const error = ref('')
const controller = new AbortController()
const used = computed(() => (library.value?.items.reduce((total, item) => total + item.size, 0) ?? 0) / (1024 ** 2))

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await action()
  } catch (failure) {
    if (!controller.signal.aborted) error.value = errorMessage(failure)
  } finally {
    busy.value = false
  }
}

async function load() {
  library.value = await api<MaterialsResponse>('/materials', { signal: controller.signal })
}

function choose(event: Event) {
  upload.value = (event.target as HTMLInputElement).files?.[0]
}

function send(event: Event) {
  const file = upload.value
  if (!file || !rights.value || !purpose.value) return
  if (library.value && file.size > library.value.max_file_bytes) {
    error.value = '请选不超过 6 MB 的文件。'
    return
  }
  const form = event.target as HTMLFormElement
  return run(async () => {
    const params = new URLSearchParams({ name: file.name, purpose: purpose.value, rights: 'true' })
    selected.value = await api<PrivateMaterial>(`/materials?${params}`, { method: 'POST', body: file, signal: controller.signal })
    form.reset()
    purpose.value = ''
    rights.value = false
    upload.value = undefined
    confirmRemoval.value = false
    await load()
    notice.value = '原文件已保存在你的私有资料库。'
  })
}

function open(item: PrivateMaterial) {
  return run(async () => {
    confirmRemoval.value = false
    selected.value = await api<PrivateMaterial>(`/materials/${item.id}`, { signal: controller.signal })
  })
}

function remove() {
  const record = selected.value
  if (!record || !confirmRemoval.value) return
  return run(async () => {
    await api(`/materials/${record.id}`, { method: 'DELETE', signal: controller.signal })
    selected.value = undefined
    confirmRemoval.value = false
    await load()
    notice.value = '原文件已从私有资料库移除。'
  })
}
onMounted(() => run(load))
onUnmounted(() => controller.abort())
</script>

<template>
  <a class="back-link" href="#/aids"><span aria-hidden="true">←</span> 返回教学工具</a>
  <header class="page-heading">
    <div><h1 tabindex="-1">私有资料</h1><p>保存获准使用的原文件，在备课时选取需要的节选。</p></div>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <p v-if="notice" class="message success" role="status">{{ notice }}</p>
  <p v-if="busy" role="status">正在处理资料…</p>
  <form class="panel chain-card" @submit.prevent="send">
    <h2>保存资料文件</h2>
    <div class="form-grid plan-fields">
      <label class="field full-width">选取原文件<input type="file" accept=".txt,.docx,.pdf" required :disabled="busy" @change="choose"></label>
      <label class="field full-width">来源或使用说明<textarea v-model.trim="purpose" rows="2" required maxlength="300"></textarea></label>
      <label class="plan-cloud full-width"><input v-model="rights" type="checkbox" required> 我有权保存这份资料，并已去除学生个人信息</label>
    </div>
    <p class="muted">每份最多 6 MB。原文件由当前账号查看和下载。</p>
    <footer class="form-actions"><button class="button primary" type="submit" :disabled="busy || !upload || !rights || !purpose">保存私有资料</button></footer>
  </form>

  <section v-if="library" class="plan-list aid-extra">
    <header class="excerpt-heading">
      <h2>我的资料</h2>
      <p class="muted">{{ used.toFixed(1) }} / {{ library.max_library_bytes / (1024 ** 2) }} MB</p>
    </header>
    <p v-if="!library.items.length" class="muted">尚未保存任何本地原文件。</p>
    <ul v-else class="panel plan-list-items">
      <li v-for="item in library.items" :key="item.id">
        <div><strong>{{ item.name }}</strong><p class="muted">{{ item.purpose }} · {{ formatDateTime(item.created_at) }}</p></div>
        <button class="button secondary" type="button" :disabled="busy" @click="open(item)">查看资料</button>
      </li>
    </ul>
  </section>

  <section v-if="selected" class="panel chain-card aid-extra" aria-label="选中的私有资料">
    <h2>{{ selected.name }}</h2>
    <p>{{ selected.purpose }}</p>
    <details v-if="selected.excerpt" class="chain-citation">
      <summary>查看自动提取的节选</summary><p class="material-preview">{{ selected.excerpt }}</p>
    </details>
    <p v-else class="muted">此文件没有可提取的文字。可下载原件查看，或手工转录必要片段。</p>
    <div class="chain-header-actions">
      <a class="button secondary" :href="`/api/materials/${selected.id}/download`">下载原文件</a>
      <button type="button" class="text-button" :disabled="busy" :aria-expanded="confirmRemoval" @click="confirmRemoval = !confirmRemoval">移除原文件</button>
    </div>
    <div v-if="confirmRemoval" class="plan-preview">
      <p>原文件将从资料库移除。请单独核对已下载文件和已保存教案中的节选。</p>
      <button class="button secondary" type="button" :disabled="busy" @click="remove">确认移除</button>
    </div>
  </section>
</template>
