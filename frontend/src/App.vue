<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { api, errorMessage, RequestError } from './api'
import SourceLibrary from './SourceLibrary.vue'
import SourceForm from './SourceForm.vue'
import SourceDetail from './SourceDetail.vue'
import ModelSettings from './ModelSettings.vue'
import KnowledgeLibrary from './KnowledgeLibrary.vue'
import KnowledgeDocument from './KnowledgeDocument.vue'
import KnowledgeFeeds from './KnowledgeFeeds.vue'
import KnowledgeCatalog from './KnowledgeCatalog.vue'
import TeachingChain from './TeachingChain.vue'
import PlanningWorkspace from './PlanningWorkspace.vue'
import PlanningEditor from './PlanningEditor.vue'
import TeachingAids from './TeachingAids.vue'
import MaterialsLibrary from './MaterialsLibrary.vue'
import WorkspaceMembers from './WorkspaceMembers.vue'
import Community from './Community.vue'
import type { PlanKey } from './planning'
import { allowLeavingDraft } from './draftGuard'

type Account = { initialized: boolean; display_name: string | null; role: 'admin' | 'reviewer' | 'teacher' | null; login_name: string | null }

const account = ref<Account>()
const route = ref(window.location.hash.slice(1))
const displayName = ref('')
const password = ref('')
const loginName = ref('owner')
const error = ref('')
const busy = ref(false)
const savedId = ref('')
const main = ref<HTMLElement>()
const local = ['localhost', '127.0.0.1'].includes(window.location.hostname)

const routePath = computed(() => route.value.split('?')[0])
const queryString = computed(() => route.value.split('?')[1] ?? '')
const candidateId = computed(() => new URLSearchParams(queryString.value).get('candidate'))
const selectedPassage = computed(() => new URLSearchParams(queryString.value).get('passage'))
const onSettings = computed(() => routePath.value === '/settings')
const onMembers = computed(() => routePath.value === '/members')
const canReview = computed(() => account.value?.role === 'admin' || account.value?.role === 'reviewer')
const onTeaching = computed(() => routePath.value === '/teaching')
const onPlanning = computed(() => routePath.value === '/planning' || routePath.value.startsWith('/planning/'))
const planKey = computed(() => /^\/planning\/(summer-quatrain|linear-equation|directions|paper-bridge|neighborhood-map|lesson-[0-9a-f]{32})$/.exec(routePath.value)?.[1] as PlanKey | undefined)
const onAids = computed(() => routePath.value === '/aids' || routePath.value.startsWith('/aids/'))
const onMaterials = computed(() => routePath.value === '/materials')
const aidId = computed(() => /^\/aids\/([0-9a-f]{32})$/.exec(routePath.value)?.[1] ?? '')
const onCommunity = computed(() => routePath.value === '/community' || routePath.value.startsWith('/community/'))
const shareId = computed(() => /^\/community\/([0-9a-f]{32})$/.exec(routePath.value)?.[1] ?? '')
const onSources = computed(() => routePath.value === '/sources' || routePath.value.startsWith('/sources/'))
const onCreate = computed(() => routePath.value === '/sources/new')
const detailId = computed(() => /^\/sources\/([\da-f-]{36})$/i.exec(routePath.value)?.[1] ?? '')
const documentId = computed(() => /^\/knowledge\/documents\/([a-z\d-]{1,70})$/.exec(routePath.value)?.[1] ?? '')

async function syncRoute() {
  const target = window.location.hash.slice(1)
  if (target !== route.value && !allowLeavingDraft()) {
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search +
      (route.value ? `#${route.value}` : ''))
    return
  }
  const previous = routePath.value
  route.value = target
  await nextTick()
  if (previous !== routePath.value) main.value?.querySelector<HTMLElement>('h1')?.focus()
}

function signedOut() {
  if (account.value) account.value = { initialized: true, display_name: null, role: null, login_name: null }
}

async function loadAccount() {
  error.value = ''
  try {
    account.value = await api<Account>('/account')
  } catch (cause) {
    error.value = errorMessage(cause)
  }
}

onMounted(() => {
  window.addEventListener('hashchange', syncRoute)
  window.addEventListener('educraft:sign-in', signedOut)
  void loadAccount()
})
onUnmounted(() => {
  window.removeEventListener('hashchange', syncRoute)
  window.removeEventListener('educraft:sign-in', signedOut)
})

async function signIn() {
  if (!account.value || busy.value) return
  const settingUp = !account.value.initialized
  busy.value = true
  error.value = ''
  try {
    account.value = await api<Account>(settingUp ? '/account/setup' : '/account/login', {
      method: 'POST',
      body: JSON.stringify({ password: password.value, ...(settingUp
        ? { display_name: displayName.value.trim() } : { login_name: loginName.value.toLowerCase().trim() || 'owner' }) }),
    })
    password.value = ''
  } catch (cause) {
    if (cause instanceof RequestError && cause.status === 409) await loadAccount()
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function signOut() {
  if (!allowLeavingDraft()) return
  error.value = ''
  try {
    await api('/account/logout', { method: 'POST' })
    signedOut()
    savedId.value = ''
    window.location.hash = '/knowledge'
  } catch (cause) {
    error.value = errorMessage(cause)
  }
}

function showSaved(id: string) {
  savedId.value = id
  window.location.hash = `/sources/${id}`
}
</script>

<template>
  <template v-if="account?.display_name">
    <a class="skip-link" href="#workspace" @click.prevent="main?.focus()">跳到主要内容</a>
    <div class="workbench">
      <aside class="sidebar">
        <a class="brand" href="#/knowledge" aria-label="EduCraft 知识检索">
          <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
          <span><strong>EduCraft</strong><small>教学工作台</small></span>
        </a>
        <nav aria-label="工作台导航">
          <a href="#/planning" :aria-current="onPlanning ? 'page' : undefined">
            <span class="nav-icon book-icon" aria-hidden="true"></span>智能备课
          </a>
          <a href="#/aids" :aria-current="onAids || onMaterials ? 'page' : undefined">
            <span class="nav-icon book-icon" aria-hidden="true"></span>教学工具
          </a>
          <a href="#/community" :aria-current="onCommunity ? 'page' : undefined">
            <span class="nav-icon chain-icon" aria-hidden="true"></span>资源共享
          </a>
          <a href="#/knowledge" :aria-current="!onSettings && !onSources && !onTeaching && !onPlanning && !onAids && !onMaterials && !onMembers && !onCommunity ? 'page' : undefined">
            <span class="nav-icon library-icon" aria-hidden="true"></span>知识检索
          </a>
          <a href="#/sources" :aria-current="onSources ? 'page' : undefined">
            <span class="nav-icon book-icon" aria-hidden="true"></span>知识来源
          </a>
          <a href="#/teaching" :aria-current="onTeaching ? 'page' : undefined">
            <span class="nav-icon chain-icon" aria-hidden="true"></span>教学依据链
          </a>
          <a href="#/settings" :aria-current="onSettings ? 'page' : undefined">
            <span class="nav-icon settings-icon" aria-hidden="true"></span>模型设置
          </a>
          <a v-if="account.role === 'admin'" href="#/members" :aria-current="onMembers ? 'page' : undefined">
            <span class="nav-icon settings-icon" aria-hidden="true"></span>成员与权限
          </a>
        </nav>
        <div class="sidebar-account">
          <span class="avatar" aria-hidden="true">{{ account.display_name.slice(0, 1) }}</span>
          <span class="account-name">{{ account.display_name }}</span>
          <button class="text-button" type="button" @click="signOut">退出</button>
        </div>
      </aside>

      <main id="workspace" ref="main" tabindex="-1" class="workspace">
        <header class="workspace-bar">
          <span>{{ onSettings || onMembers ? '设置' : onTeaching || onPlanning || onAids || onMaterials || onCommunity ? '备课' : '知识库' }}</span>
          <span class="local-label"><span aria-hidden="true"></span>{{ local ? '本地工作区' : '教学工作区' }}</span>
        </header>
        <div class="workspace-content">
          <p v-if="error" class="message error" role="alert">{{ error }}</p>
          <ModelSettings v-if="onSettings" />
          <WorkspaceMembers v-else-if="onMembers && account.role === 'admin'" />
          <PlanningEditor v-else-if="planKey" :plan-key="planKey" :query-string="queryString" :key="route" />
          <PlanningWorkspace v-else-if="onPlanning" />
          <MaterialsLibrary v-else-if="onMaterials" />
          <TeachingAids v-else-if="onAids" :aid-id="aidId" :key="aidId" />
          <Community v-else-if="onCommunity" :id="shareId" :key="shareId" :can-review="canReview" />
          <TeachingChain v-else-if="onTeaching" />
          <SourceForm v-else-if="onCreate" @saved="showSaved" />
          <SourceDetail v-else-if="detailId" :key="detailId" :id="detailId" :recently-saved="savedId === detailId" />
          <SourceLibrary v-else-if="onSources" />
          <KnowledgeDocument v-else-if="documentId" :id="documentId" :key="documentId" :selected-id="selectedPassage" :can-review="canReview" />
          <KnowledgeFeeds v-else-if="routePath === '/knowledge/feeds'" :can-review="canReview" />
          <KnowledgeCatalog v-else-if="routePath === '/knowledge/catalog'" :key="candidateId ?? 'catalog'" :can-review="canReview" :candidate-id="candidateId" />
          <KnowledgeLibrary v-else :query-string="queryString" :show-documents="routePath === '/knowledge/documents'" :can-review="canReview" />
        </div>
      </main>
    </div>
  </template>

  <main v-else class="entry-page">
    <div class="entry-layout">
      <div class="entry-intro">
        <div class="brand entry-brand">
          <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
          <strong>EduCraft</strong>
        </div>
        <h1>教学工作台</h1>
        <p>整理课标、教材和政策，把每条教学依据留在可以追溯的来源上。</p>
      </div>
      <section class="panel entry-card" aria-label="本地工作台登录">
        <form v-if="account" @submit.prevent="signIn">
          <h2>{{ account.initialized ? '登录工作台' : '创建本地账号' }}</h2>
          <p v-if="!account.initialized" class="muted">首次使用，请设置称呼和登录密码。资料保存在这台电脑上。</p>
          <label v-if="account.initialized" class="field">登录账号<input v-model="loginName" maxlength="40" autocomplete="username"></label>
          <label v-if="!account.initialized" class="field">
            教师称呼
            <input v-model="displayName" name="display_name" required maxlength="60" autocomplete="nickname" placeholder="例如：王老师">
          </label>
          <label class="field">
            登录密码
            <input v-model="password" type="password" name="password" required minlength="8" maxlength="128"
                   :autocomplete="account.initialized ? 'current-password' : 'new-password'" placeholder="至少 8 个字符">
          </label>
          <p v-if="error" class="message error" role="alert">{{ error }}</p>
          <button class="button primary entry-submit" type="submit" :disabled="busy">
            {{ busy ? '正在进入…' : (account.initialized ? '登录' : '创建并进入') }}
          </button>
        </form>
        <template v-else-if="error">
          <h2>暂时无法打开</h2>
          <p class="message error" role="alert">{{ error }}</p>
          <button class="button primary" type="button" @click="loadAccount">重试</button>
        </template>
        <p v-else role="status">正在打开工作台…</p>
      </section>
    </div>
  </main>
</template>
