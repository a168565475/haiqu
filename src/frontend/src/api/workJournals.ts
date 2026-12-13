import { isAxiosError } from 'axios'
import type { JournalCycle, JournalPage, WorkJournal } from '@/types/workJournals'
import { apiClient } from './request'

const root = '/api/v1/wecom/journals/'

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
