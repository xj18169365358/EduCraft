<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage } from './api'

type Provider = 'disabled' | 'ollama' | 'deepseek' | 'openai'
type Settings = { provider: Provider; model: string }
type Vault = { available: boolean; providers: ('deepseek' | 'openai')[] }
const settings = ref<Settings>()
const reviewer = ref<Settings>()
const reviewNotice = ref('')
const reviewError = ref('')
const reviewBusy = ref(false)
const vault = ref<Vault>()
const secretProvider = ref<'deepseek' | 'openai'>('openai')
const secret = ref('')
const secretNotice = ref('')
const secretError = ref('')
const secretBusy = ref(false)
const key = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const embedding = ref('')
const embeddingBusy = ref(false)
const embeddingNotice = ref('')
const embeddingError = ref('')
const controller = new AbortController()
const cloud = computed(() => settings.value?.provider === 'deepseek' || settings.value?.provider === 'openai')

async function load() {
  error.value = ''
  try {
    const [chat, retrieval, second, credentials] = await Promise.all([
      api<Settings>('/model-settings', { signal: controller.signal }),
      api<{ model: string }>('/model-settings/embedding', { signal: controller.signal }),
      api<Settings>('/model-settings/reviewer', { signal: controller.signal }),
      api<Vault>('/model-settings/credentials', { signal: controller.signal }),
    ])
    settings.value = chat
    embedding.value = retrieval.model
    reviewer.value = second
    vault.value = credentials
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause)
  }
}

async function updateReviewer() {
  if (!reviewer.value || reviewBusy.value) return
  reviewBusy.value = true
  reviewNotice.value = ''
  reviewError.value = ''
  try {
    reviewer.value = await api<Settings>('/model-settings/reviewer', {
      method: 'PUT', body: JSON.stringify(reviewer.value), signal: controller.signal,
    })
    reviewNotice.value = reviewer.value.provider === 'disabled' ? '第二模型复核已关闭。' : '复核模型已保存。'
  } catch (cause) {
    if (!controller.signal.aborted) reviewError.value = errorMessage(cause)
  } finally {
    reviewBusy.value = false
  }
}

async function setSecret(method: 'PUT' | 'DELETE') {
  if (secretBusy.value) return
  secretBusy.value = true
  secretNotice.value = ''
  secretError.value = ''
  try {
    await api(`/model-settings/credentials/${secretProvider.value}`, {
      method, ...(method === 'PUT' ? { body: JSON.stringify({ key: secret.value }) } : {}), signal: controller.signal,
    })
    vault.value = await api<Vault>('/model-settings/credentials', { signal: controller.signal })
    secretNotice.value = method === 'PUT' ? '密钥已保存在 Windows 凭据管理器。' : '已移除此服务商的保存密钥。'
  } catch (cause) {
    if (!controller.signal.aborted) secretError.value = errorMessage(cause)
  } finally {
    secret.value = ''
    secretBusy.value = false
  }
}

async function saveEmbedding() {
  if (embeddingBusy.value) return
  embeddingBusy.value = true
  embeddingError.value = ''
  embeddingNotice.value = ''
  try {
    const saved = await api<{ model: string }>('/model-settings/embedding', {
      method: 'PUT', body: JSON.stringify({ model: embedding.value }), signal: controller.signal,
    })
    embedding.value = saved.model
    embeddingNotice.value = saved.model ? '已保存本地向量模型。' : '本地语义检索已关闭。'
  } catch (cause) {
    if (!controller.signal.aborted) embeddingError.value = errorMessage(cause)
  } finally {
    embeddingBusy.value = false
  }
}

onMounted(load)
onUnmounted(() => controller.abort())

function clearNotice() {
  notice.value = ''
  error.value = ''
}

async function update(check: boolean) {
  if (!settings.value || busy.value) return
  const data = { ...settings.value }
  busy.value = true
  clearNotice()
  try {
    if (check) {
      const result = await api<{ message: string }>('/model-settings/check', {
        method: 'POST', body: JSON.stringify({ ...data, key: key.value }),
      })
      notice.value = result.message
    } else {
      settings.value = await api<Settings>('/model-settings', { method: 'PUT', body: JSON.stringify(data) })
      notice.value = '模型设置已保存。'
    }
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    key.value = ''
    busy.value = false
  }
}
</script>

<template>
  <header class="page-heading">
    <div>
      <h1 tabindex="-1">模型设置</h1>
      <p>可选配 AI 服务。登记和查阅来源无需模型。</p>
    </div>
  </header>
  <p v-if="error && !settings" class="message error" role="alert">{{ error }}</p>
  <button v-if="error && !settings" class="button secondary" type="button" @click="load">重新读取</button>
  <p v-else-if="!settings" role="status">正在读取设置…</p>
  <form v-if="settings" class="panel record-form" @submit.prevent="update(false)">
    <div class="form-grid">
      <label class="field full-width">
        模型服务
        <select v-model="settings.provider" :disabled="busy" @change="key = ''; clearNotice()">
          <option value="disabled">关闭</option>
          <option value="ollama">Ollama（本地）</option>
          <option value="deepseek">DeepSeek</option>
          <option value="openai">OpenAI</option>
        </select>
      </label>
      <label v-if="settings.provider !== 'disabled'" class="field full-width">
        模型名称
        <input v-model="settings.model" required maxlength="120" :disabled="busy" placeholder="输入服务商显示的模型名称" @input="clearNotice">
      </label>
      <label v-if="cloud" class="field full-width">
        API 密钥
        <input v-model="key" type="password" maxlength="512" :disabled="busy" autocomplete="off" placeholder="仅在测试连接时填写" @input="clearNotice">
        <span class="optional">连接测试只查询所选服务商的模型列表。可使用单独保存在本机的密钥。</span>
      </label>
    </div>
    <p v-if="error" class="message error" role="alert">{{ error }}</p>
    <p v-if="notice" class="message success" role="status">{{ notice }}</p>
    <footer class="form-actions">
      <button v-if="settings.provider !== 'disabled'" class="button secondary" type="button" :disabled="busy || !settings.model.trim()" @click="update(true)">测试连接</button>
      <button class="button primary" type="submit" :disabled="busy">{{ busy ? '处理中…' : '保存设置' }}</button>
    </footer>
  </form>
  <form v-if="reviewer" class="panel chain-card aid-extra" @submit.prevent="updateReviewer">
    <h2>第二模型复核</h2>
    <p class="muted">备课时可让第一模型起草，第二模型检查依据、实施条件和评价缺项。老师决定是否采用。</p>
    <div class="form-grid plan-fields">
      <label class="field">复核服务<select v-model="reviewer.provider" :disabled="reviewBusy">
        <option value="disabled">关闭</option><option value="ollama">Ollama（本地）</option>
        <option value="deepseek">DeepSeek</option><option value="openai">OpenAI</option>
      </select></label>
      <label v-if="reviewer.provider !== 'disabled'" class="field">复核模型名称
        <input v-model.trim="reviewer.model" required maxlength="120" :disabled="reviewBusy">
      </label>
    </div>
    <p v-if="reviewError" class="message error" role="alert">{{ reviewError }}</p>
    <p v-if="reviewNotice" class="message success" role="status">{{ reviewNotice }}</p>
    <footer class="form-actions"><button class="button primary" type="submit" :disabled="reviewBusy">保存复核模型</button></footer>
  </form>
  <form v-if="vault?.available" class="panel chain-card aid-extra" @submit.prevent="setSecret('PUT')">
    <h2>本机保存的模型密钥</h2>
    <p class="muted">可将密钥交给 Windows 凭据管理器，方便之后在明确同意云调用时使用。教案和数据库备份不含密钥。</p>
    <div class="form-grid plan-fields">
      <label class="field">服务商<select v-model="secretProvider" :disabled="secretBusy" @change="secret = ''">
        <option value="openai">OpenAI</option><option value="deepseek">DeepSeek</option>
      </select></label>
      <label class="field">密钥<input v-model="secret" type="password" maxlength="512" required autocomplete="off" :disabled="secretBusy"></label>
    </div>
    <p v-if="vault.providers.includes(secretProvider)" class="muted">此服务商已有本机密钥。</p>
    <p v-if="secretError" class="message error" role="alert">{{ secretError }}</p>
    <p v-if="secretNotice" class="message success" role="status">{{ secretNotice }}</p>
    <footer class="form-actions">
      <button v-if="vault.providers.includes(secretProvider)" class="button secondary" type="button" :disabled="secretBusy" @click="setSecret('DELETE')">移除保存的密钥</button>
      <button class="button primary" type="submit" :disabled="secretBusy || !secret.trim()">保存到 Windows</button>
    </footer>
  </form>
  <form v-if="settings" class="panel chain-card aid-extra" @submit.prevent="saveEmbedding">
    <h2>本地语义检索</h2>
    <label class="field">Ollama 向量模型
      <input v-model.trim="embedding" maxlength="120" :disabled="embeddingBusy" placeholder="例如 bge-m3:latest">
    </label>
    <p class="muted">填写已安装且运行在本机的向量模型。留空即可关闭，关键词检索仍可使用。</p>
    <p v-if="embeddingError" class="message error" role="alert">{{ embeddingError }}</p>
    <p v-if="embeddingNotice" class="message success" role="status">{{ embeddingNotice }}</p>
    <footer class="form-actions"><button class="button primary" type="submit" :disabled="embeddingBusy">保存检索设置</button></footer>
  </form>
</template>
