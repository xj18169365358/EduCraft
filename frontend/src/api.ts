export class RequestError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message)
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      headers: { ...options.headers, ...(typeof options.body === 'string' ? { 'Content-Type': 'application/json' } : {}) },
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('无法连接工作台，请确认启动窗口还开着。')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    if (response.status === 401 && !path.startsWith('/account/')) {
      window.dispatchEvent(new Event('educraft:sign-in'))
    }
    throw new RequestError(typeof body?.detail === 'string' ? body.detail : '操作未完成，请稍后再试。', response.status)
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '操作未完成，请重试。'
}

export const sourceKinds = {
  curriculum: '课程标准',
  policy: '教育政策',
  textbook: '教材',
  research: '学术研究',
  case: '教学案例',
  other: '其他',
} as const

export type SourceKind = keyof typeof sourceKinds
export type SourceInput = { name: string; organization: string; kind: SourceKind; url: string; notes: string }
export type Source = SourceInput & { id: string; review_status: string; created_at: string }

const dateFormatter = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium' })
export const formatDate = (date: string) => dateFormatter.format(new Date(date))
const timeFormatter = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
export const formatDateTime = (date: string) => timeFormatter.format(new Date(date))
