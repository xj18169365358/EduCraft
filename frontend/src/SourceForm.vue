<script setup lang="ts">
import { reactive, ref } from 'vue'
import { api, errorMessage, type Source, type SourceInput, sourceKinds } from './api'
import { attachDraftGuard } from './draftGuard'

const emit = defineEmits<{ saved: [id: string] }>()
const id = crypto.randomUUID()
const draft = reactive<SourceInput>({ name: '', organization: '', kind: 'curriculum', url: '', notes: '' })
const busy = ref(false)
const saved = ref(false)
const error = ref('')
attachDraftGuard(() => !saved.value && !!(draft.name || draft.organization || draft.url || draft.notes))

async function save() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const source = await api<Source>(`/sources/${id}`, { method: 'PUT', body: JSON.stringify(draft) })
    saved.value = true
    emit('saved', source.id)
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <a class="back-link" href="#/sources"><span aria-hidden="true">←</span> 返回来源列表</a>
  <header class="page-heading narrow-heading">
    <div>
      <h1 tabindex="-1">新建来源</h1>
      <p>填写可追溯的原始出处。保存后，来源会标为待核验。</p>
    </div>
  </header>
  <form class="panel record-form" @submit.prevent="save">
    <div class="form-grid">
      <label class="field full-width">
        来源名称
        <input v-model="draft.name" required maxlength="160" placeholder="例如：义务教育课程方案和课程标准（2022 年版）">
      </label>
      <label class="field">
        发布机构
        <input v-model="draft.organization" required maxlength="120" placeholder="例如：教育部">
      </label>
      <label class="field">
        资料类别
        <select v-model="draft.kind" required>
          <option v-for="(label, value) in sourceKinds" :key="value" :value="value">{{ label }}</option>
        </select>
      </label>
      <label class="field full-width">
        原始网址
        <input v-model="draft.url" type="url" required maxlength="2083" inputmode="url" placeholder="https://">
      </label>
      <label class="field full-width">
        <span>备注 <span class="optional">选填</span></span>
        <textarea v-model="draft.notes" rows="3" maxlength="1000" placeholder="可记录文号、版本或查阅提示。"></textarea>
      </label>
    </div>
    <p v-if="error" class="message error" role="alert">{{ error }}</p>
    <footer class="form-actions">
      <a class="button secondary" href="#/sources">取消</a>
      <button class="button primary" type="submit" :disabled="busy">{{ busy ? '正在保存…' : '保存来源' }}</button>
    </footer>
  </form>
</template>
