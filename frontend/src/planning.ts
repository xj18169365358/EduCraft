import type { KnowledgeDocument, Passage, PolicyReview, TrustReview } from './knowledge'

export const planSections = {
  textbook_analysis: '教材与教学内容解读', learning_assumptions: '学情假设和课前核对',
  goals: '教学目标', focus: '教学重点与难点', questions: '课堂问题链',
  assessment: '课堂评价', resources: '教学资源与实施条件',
} as const

export type Section = keyof typeof planSections
export type PlanKey = 'summer-quatrain' | 'linear-equation' | 'directions' | 'paper-bridge' | 'neighborhood-map' | `lesson-${string}`
export const planSubjects = { chinese: '语文', math: '数学', english: '英语', science: '科学', geography: '地理', other: '其他学科' } as const
export const grades = ['一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '七年级', '八年级', '九年级']
export const citationUses = { goals: '教学目标', focus: '教材与重难点', research: '教育理论', strategy: '教学策略', activities: '教学活动', assessment: '课堂评价' } as const
export const schoolSystems = { '': '待核对', 'six-three': '六三学制', 'five-four': '五四学制', other: '其他学制' } as const
export type PlanSubject = keyof typeof planSubjects
export type EvidenceChoice = { passage_id: number; use: keyof typeof citationUses; reason: string }
export type Activity = { name: string; minutes: number; teacher: string; learner: string; outcome: string; risk: string }
export type GoalAlignment = { goal: string; activity: string; task: string; criterion: string; passage_ids: number[] }
export type PlanData = Record<Section, string> & {
  title: string; grade: string; lesson_type: string; duration: number; textbook: string; volume: string; unit: string;
  textbook_confirmed: boolean;
  audience: string; material_excerpt: string; prior_knowledge: string; learning_experience: string;
  material_file: string | null;
  observed_difficulties: string; teacher_check: string; pathway: string; activity_origin: '' | 'ai';
  generated_path_note: string; activities: Activity[];
  suggestion_origins: Partial<Record<Section, 'offline' | 'ai'>>;
  subject: PlanSubject | null; citations: EvidenceChoice[];
  school_system: keyof typeof schoolSystems; region: 'national' | 'beijing' | 'other'; region_name: string;
  textbook_ref: string | null; alignments: GoalAlignment[];
}
export type QualityFinding = { dimension: string; result: '通过' | '复核' | '缺项'; issue: string; reason: string; suggestion: string }
export type PlanReference = {
  supplement?: boolean;
  use: string; reason: string; document: KnowledgeDocument; passage: Passage;
  status: 'verified' | 'needs_review' | 'changed' | 'unavailable'; access: string;
  policy_classification?: PolicyReview['classification'] | null;
  trust_classification?: TrustReview['classification'] | null; trust_note?: string;
}
export type PlanView = {
  subject_id: PlanSubject;
  key: PlanKey; subject: string; scope: string; grades: string[]; paths: Record<string, string>; saved_at: string; custom: boolean;
  version: number; current_version: number; data: PlanData;
  goal_example: { rows: GoalAlignment[]; checks: { references: number[]; warnings: string[] }[] } | null;
  evidence: { chain_version: number | null; references: PlanReference[]; gaps: string[]; textbook?: KnowledgeDocument;
    pending_goals?: number[];
    goal_reviews?: Record<string, { version: number; at: string }>;
    goal_checks: { references: number[]; warnings: string[] }[];
    material_original?: { id: string; name: string; available: boolean };
    layers: { label: string; note: string; references: number[]; status: '有原文关联' | '教师记录待复核' | '缺少可用依据'; action: string }[];
  };
  quality: QualityFinding[];
}
export type PlanSummary = { key: PlanKey; title: string; scope: string; subject: string; current_version: number | null; custom: boolean }
export type PlanVersion = { version: number; saved_at: string }
export type PlanSuggestion = { text: string; label: string; origin: 'offline' | 'ai'; review?: string; review_error?: string }
export type DraftPath = { title: string; reason: string; activities: Activity[]; schedule_adjusted: boolean }
export type PathSuggestions = Omit<PlanSuggestion, 'text'> & { paths: DraftPath[] }
export type PathPreview = { id: string; description: string; activities: Activity[]; alignments: GoalAlignment[] }

export const activityFields = { teacher: '教师活动', learner: '学生活动', outcome: '预期产出', risk: '实施调整' } as const
export const pathLabels: Record<string, string> = {
  reading: '从诵读进入理解', evidence: '用诗句证据卡研读', context: '从现实情境列方程', balance: '用等式图示解释变形',
  map: '同伴地图任务', roleplay: '模拟问路对话', compare: '比较两种纸桥', redesign: '依据记录改进纸桥',
  'map-reading': '比较两条路线', 'map-redesign': '用图上证据修改路线',
}

export function comparePlan(base: PlanData, current: PlanData) {
  const labels: Partial<Record<keyof PlanData, string>> = {
    ...planSections, title: '课题', grade: '年级', lesson_type: '课型', duration: '时长', textbook: '教材版本',
    volume: '册次', unit: '单元', textbook_confirmed: '实际教材确认', audience: '授课对象', material_excerpt: '资料节选', prior_knowledge: '已有知识',
    learning_experience: '学习经验', observed_difficulties: '观察到的困难', teacher_check: '自定义检查',
    pathway: '教学路径', generated_path_note: 'AI 路径的设计理由', activities: '教学过程', citations: '原文依据', subject: '学科', school_system: '学制',
    region: '地区', region_name: '具体地区', textbook_ref: '教材目录条目', alignments: '目标与评价对应',
  }
  const show = (key: keyof PlanData, data: PlanData) => {
    if (key === 'activities') return data.activities.map(step => `${step.name}（${step.minutes} 分钟）\n${step.teacher}\n${step.learner}\n${step.outcome}\n${step.risk}`).join('\n\n')
    if (key === 'citations') return data.citations.map(ref => `${citationUses[ref.use]} · 摘录 ${ref.passage_id}\n${ref.reason}`).join('\n\n')
    if (key === 'alignments') return data.alignments.map(row => [row.goal, row.activity, row.task, row.criterion,
      row.passage_ids.length ? '摘录编号 ' + row.passage_ids.join('、') : '暂无原文关联'].join('\n')).join('\n\n')
    if (key === 'school_system') return schoolSystems[data.school_system]
    if (key === 'region') return { national: '全国', beijing: '北京', other: '其他地区' }[data.region]
    if (key === 'textbook_ref') return data.textbook_ref ?? ''
    if (key === 'textbook_confirmed') return data.textbook_confirmed ? '教师已核对版次' : '版次待核对'
    if (key === 'subject') return data.subject ? planSubjects[data.subject] : ''
    if (key === 'pathway') return pathLabels[data.pathway] ?? data.pathway
    return String(data[key])
  }
  return (Object.keys(labels) as (keyof PlanData)[]).filter(key => JSON.stringify(base[key]) !== JSON.stringify(current[key]))
    .map(key => ({ label: labels[key], before: show(key, base), after: show(key, current) }))
}
