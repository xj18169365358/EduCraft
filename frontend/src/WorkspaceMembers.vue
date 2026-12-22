<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage } from './api'

type Member = { id: number; login_name: string; display_name: string; role: 'admin' | 'reviewer' | 'teacher'; enabled: boolean }
const labels = { admin: '管理员', reviewer: '审核员', teacher: '教师' } as const
const members = ref<Member[]>([])
const loginName = ref('')
const name = ref('')
const password = ref('')
const role = ref<'teacher' | 'reviewer'>('teacher')
const form = ref(false)
const pending = ref<Member>()
const working = ref(false)
const error = ref('')
const controller = new AbortController()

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
  return run(async () => { members.value = await api<Member[]>('/members', { signal: controller.signal }) })
}

function add() {
  return run(async () => {
    const member = await api<Member>('/members', { method: 'POST', signal: controller.signal, body: JSON.stringify({
      login_name: loginName.value.toLowerCase(), display_name: name.value, password: password.value, role: role.value,
    }) })
    members.value.push(member)
    loginName.value = ''
    name.value = ''
    password.value = ''
    role.value = 'teacher'
    form.value = false
  })
}

function update(member: Member) {
  return run(async () => {
    const changed = await api<Member>(`/members/${member.id}`, { method: 'PUT', signal: controller.signal, body: JSON.stringify({ enabled: !member.enabled }) })
    members.value = members.value.map(user => user.id === changed.id ? changed : user)
    pending.value = undefined
  })
}

onMounted(load)
onUnmounted(() => controller.abort())
</script>

<template>
  <header class="page-heading">
    <div><h1 tabindex="-1">成员与权限</h1><p>为当前工作区的教师和审核员建立账号。个人教案和教学材料仅本人可读。</p></div>
    <button class="button primary" type="button" :aria-expanded="form" @click="form = !form; password = ''">添加成员</button>
  </header>
  <p v-if="error" class="message error" role="alert">{{ error }}</p>
  <form v-if="form" class="panel chain-card plan-create" @submit.prevent="add">
    <h2>添加成员</h2>
    <div class="form-grid plan-fields">
      <label class="field">登录账号<input v-model.trim="loginName" required minlength="2" maxlength="40" pattern="[a-zA-Z0-9][a-zA-Z0-9_\-]{1,39}" autocomplete="off"></label>
      <label class="field">显示称呼<input v-model.trim="name" required maxlength="60"></label>
      <label class="field">权限<select v-model="role"><option value="teacher">教师</option><option value="reviewer">审核员</option></select></label>
      <label class="field">初始密码<input v-model="password" type="password" required minlength="8" maxlength="128" autocomplete="new-password"></label>
    </div>
    <p class="muted">教师可以备课、登记资料并提交待核验摘录。审核员还可以核对资料、记录政策效力并管理更新计划。</p>
    <footer class="form-actions"><button class="button primary" type="submit" :disabled="working">创建本地账号</button></footer>
  </form>
  <section class="panel" aria-label="工作区成员">
    <ul class="plan-list-items">
      <li v-for="member in members" :key="member.id">
        <div><strong>{{ member.display_name }}</strong><p class="muted">{{ member.login_name }} · {{ labels[member.role] }}{{ member.enabled ? '' : ' · 已停用' }}</p></div>
        <button v-if="member.role !== 'admin'" class="button secondary" type="button" :disabled="working"
          @click="member.enabled ? pending = member : update(member)">{{ member.enabled ? '停用账号' : '恢复账号' }}</button>
      </li>
    </ul>
  </section>
  <section v-if="pending" class="plan-preview">
    <p>停用 {{ pending.display_name }} 后，此账号的现有登录会失效，原有资料保留。</p>
    <button class="button primary" type="button" :disabled="working" @click="update(pending)">确认停用</button>
    <button class="text-button" type="button" @click="pending = undefined">取消</button>
  </section>
</template>
