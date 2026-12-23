export const kinds = { curriculum: '课程方案与课标', policy: '教育政策', textbook: '教材', research: '学术研究', case: '教学案例' } as const
export const subjects = { general: '通用', chinese: '语文', math: '数学', english: '英语', science: '科学', geography: '地理', other: '其他学科' } as const
export const regions = { national: '全国', beijing: '北京', other: '其他地方', international: '国际' } as const
export const stages = { all: '小学与初中', primary: '小学', middle: '初中' } as const
export const origins = { official: '官方来源', publisher: '出版物', academic: '学术研究', teacher_authorized: '教师授权资料', ai_simulation: 'AI 模拟案例' } as const
export type SourceProfile = {
  origin: keyof typeof origins; metadata_status: 'verified' | 'pending'; reviewed_at: string | null; reviewer: string | null;
  review_note: string; region_note: string; stage: keyof typeof stages; grade: string; school_system: string; volume: string;
  unit: string; topic: string; keywords: string; author: string; reported_date: string; implementation: string;
  identifier: string; method: string; applicability: string; use_note: string; excerpt_permission: boolean; replaces: string | null;
  license_name?: string; license_url?: string;
}

export type KnowledgeDocument = {
  id: string; title: string; organization: string; kind: keyof typeof kinds; subject: keyof typeof subjects;
  region: keyof typeof regions; edition: string; url: string; file_format: 'pdf' | 'html'; page_count: number | null;
  effect_note: string; imported_at: string; source_profile: SourceProfile | null;
  official_facts?: { formed?: string; published?: string; implementation?: string; identifier?: string; validity_checked?: string; reference_url?: string } | null;
}

export type Passage = {
  grades?: string[];
  id: number; section: string; stage: keyof typeof stages; body: string; pdf_page: number | null;
  print_page: string | null; anchor: string | null; review_status: 'pending' | 'verified';
  reviewed_at: string | null; reviewed_by: string | null; original_url: string;
}

export type KnowledgeCheck = { status: 'unchanged' | 'changed' | 'unavailable'; detail: string; checked_at: string; observed_sha256: string | null }
export const policyStatuses = { pending: '待核验', current: '现行', revised: '已修订', repealed: '已废止', expired: '已失效' } as const
export type PolicyReview = { classification: keyof typeof policyStatuses; basis: string; basis_url: string; reviewer: string; reviewed_at: string }
export const trustStatuses = { accepted: '恢复可引用', pending: '待复核', unavailable: '来源失效', superseded: '版本过期', disputed: '存在争议' } as const
export type TrustReview = { classification: keyof typeof trustStatuses; note: string; basis_url: string; reviewer: string; reviewed_at: string }
export type DocumentDetail = KnowledgeDocument & {
  passages: Passage[]; last_check: KnowledgeCheck | null; last_success: KnowledgeCheck | null; checks: KnowledgeCheck[];
  baseline_sha256: string; source_changed: boolean; monitor: { hours: number; next_check: string } | null; policy_review: PolicyReview | null;
  policy_history: PolicyReview[];
  trust_history: TrustReview[]; publication_pending: boolean;
}
export type SearchResult = Passage & { document: KnowledgeDocument; source_changed: boolean;
  policy_classification: keyof typeof policyStatuses | null; trust_classification: keyof typeof trustStatuses | null; publication_pending: boolean;
}
export type SearchResponse = { results: SearchResult[]; more: boolean; related: string[] }
export type Counts = { documents: number; verified: number; pending: number }
export type Overview = { counts: Counts; documents: KnowledgeDocument[]; review_documents: string[] }
export type ImportResult = { documents_added: number; passages_added: number; counts: Counts }
export type VersionComparison = { previous: KnowledgeDocument; current: KnowledgeDocument; previous_count: number; current_count: number;
  differences: { section: string; before: Passage[]; after: Passage[] }[] }
export type FeedCandidate = { id: string; feed_id: string; title: string; url: string;
  status: 'detected' | 'downloaded' | 'pending' | 'indexed'; detected_at: string; downloaded_at: string | null;
  document_id: string | null; file_format: 'html' | 'pdf' | null; note: string; approved_at: string | null; approved_by: string | null }
