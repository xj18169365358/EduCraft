import type { KnowledgeDocument, Passage } from './knowledge'

export const teachingKeys = ['goal', 'activity', 'assessment'] as const
export type TeachingKey = typeof teachingKeys[number]
export type EvidenceOption = { document: KnowledgeDocument; passage: Passage }
export type LinkStatus = 'verified' | 'needs_review' | 'changed' | 'unavailable'
export type TeachingLink = EvidenceOption & { reason: string; status: LinkStatus; latest_check_unavailable: boolean }
export type TeachingNode = {
  label: string; content: string; depends_on: TeachingKey[]; links: TeachingLink[]; gaps: string[];
}
export type TeachingChain = {
  title: string; scope: string; version: number; saved_at: string;
  textbook_note: string; learner_note: string; nodes: Record<TeachingKey, TeachingNode>;
}

export type NodeDraft = { content: string; links: { passage_id: number; reason: string }[]; confirm_alignment: boolean }
export type ChainDraft = {
  base_version: number; textbook_note: string; learner_note: string; nodes: Record<TeachingKey, NodeDraft>;
}

export const teachingStatus: Record<LinkStatus, string> = {
  verified: '课标关联已核对',
  needs_review: '关联待复核',
  changed: '官网原文有变化，待复核',
  unavailable: '已保存的依据版本当前不可用',
}

export function makeDraft(chain: TeachingChain): ChainDraft {
  const draftNode = (node: TeachingNode): NodeDraft => ({
    content: node.content, confirm_alignment: false,
    links: node.links.map(link => ({ passage_id: link.passage.id, reason: link.reason })),
  })
  return {
    base_version: chain.version, textbook_note: chain.textbook_note, learner_note: chain.learner_note,
    nodes: { goal: draftNode(chain.nodes.goal), activity: draftNode(chain.nodes.activity), assessment: draftNode(chain.nodes.assessment) },
  }
}
