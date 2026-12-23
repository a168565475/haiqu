import { isAxiosError, type AxiosResponse } from 'axios'
import type { JournalCycle, JournalDay, JournalPage, SavedJournalDay, WorkJournal } from '@/types/workJournals'
import { apiClient } from './request'

const root = '/api/v1/wecom/journals/'

function dayResult(response: AxiosResponse<JournalDay>) {
  const etag = response.headers.etag
  if (typeof etag !== 'string' || !etag) throw new Error('缺少日志版本，请重新读取。')
  return { ...response.data, etag }
}

export async function getJournalDay(date: string, signal: AbortSignal, refreshVersion?: string): Promise<SavedJournalDay> {
  const url = root + 'day/'
  const read = async () => dayResult(await apiClient.get<JournalDay>(url, { params: { date }, signal }))
  let version = refreshVersion
  if (!version) {
    const day = await read()
    // 已经查过但没有提交的日期也属于已保存的结果。
    if (day.saved_at !== null) return { ...day, saved_at: day.saved_at }
    version = day.etag
  }
  try {
    const result = dayResult(await apiClient.post<JournalDay>(url, { date }, {
      signal, headers: { 'If-Match': version }, timeout: 90000,
    }))
    if (!result.saved_at) throw new Error('未返回日志保存时间，请重新读取。')
    return { ...result, saved_at: result.saved_at }
  } catch (error) {
    // 其他人已刷新时直接展示最新保存的结果，避免旧请求再次覆盖。
    if (isAxiosError(error) && error.response?.status === 412) {
      const latest = await read()
      if (latest.saved_at) return { ...latest, saved_at: latest.saved_at }
    }
    throw error
  }
}

export async function getWorkJournals(date: string, signal: AbortSignal): Promise<WorkJournal[]> {
  const records = new Map<string, WorkJournal>()
  let cursor = 0
  while (true) {
    const { data: page } = await apiClient.get<JournalPage>(root, { params: { date, cursor }, signal, timeout: 30000 })
    for (const row of page.data) records.set(row.id, row)
    if (page.next_cursor === null) break
    cursor = page.next_cursor
  }
  return [...records.values()].sort((a, b) => b.submitted_at - a.submitted_at)
}

export async function getJournalStatistics(date: string, templateId: string, signal: AbortSignal) {
  const response = await apiClient.get<{ data: JournalCycle[] }>(root + 'statistics/', {
    params: { date, template_id: templateId }, signal, timeout: 20000,
  })
  return response.data.data
}

export function journalError(error: unknown) {
  if (isAxiosError(error)) {
    const status = error.response?.status
    if (status === 401 || status === 403) return { denied: true, message: '当前账号无权查看工作日志，或登录已失效。' }
    if (status === 429) return { denied: false, message: '查询过于频繁，请稍后重试。' }
    const message = error.response?.data?.error?.message
    if (typeof message === 'string' && message) return { denied: false, message }
  }
  return { denied: false, message: '暂时无法读取企业微信汇报，请检查网络后重试。' }
}
