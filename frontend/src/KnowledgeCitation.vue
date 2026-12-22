<script setup lang="ts">
import { kinds, type KnowledgeDocument, type Passage } from './knowledge'

defineProps<{ passage: Passage; document?: KnowledgeDocument; sourceChanged?: boolean }>()
</script>

<template>
  <article class="citation">
    <div class="citation-meta">
      <a v-if="document" class="citation-document" :href="`#/knowledge/documents/${document.id}`">{{ document.title }}</a>
      <span v-if="document?.kind === 'research'" class="category">{{ kinds.research }}</span>
      <span class="status" :class="{ pending: passage.review_status === 'pending' }">
        {{ passage.review_status === 'verified' ? '摘录已核验' : '待核验' }}
      </span>
    </div>
    <h3>{{ passage.section }}</h3>
    <blockquote>{{ passage.body }}</blockquote>
    <p v-if="sourceChanged" class="citation-warning">原文曾检测到变化，请按版本复核。</p>
    <template v-if="document?.source_profile?.license_name">
      <p class="muted">{{ document.source_profile.use_note }}
        <a :href="document.source_profile.license_url" target="_blank" rel="noopener noreferrer">{{ document.source_profile.license_name }}</a>
      </p>
    </template>
    <div class="citation-actions">
      <a v-if="document && !passage.pdf_page" class="source-link" :href="`#/knowledge/documents/${document.id}?passage=${passage.id}`">定位原文条款</a>
      <a class="source-link" :href="passage.original_url" target="_blank" rel="noopener noreferrer">
        {{ passage.pdf_page ? `打开原文 · PDF 第 ${passage.pdf_page} 页` : document?.source_profile ? '打开原始出处' : '打开官方原文' }} <span aria-hidden="true">↗</span>
      </a>
      <span v-if="passage.print_page" class="muted">印刷页 {{ passage.print_page }}</span>
    </div>
    <slot></slot>
  </article>
</template>
