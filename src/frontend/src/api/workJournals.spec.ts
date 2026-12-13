import { afterEach, describe, expect, it } from 'vitest'
import type { AxiosRequestConfig } from 'axios'
import { apiClient } from './request'
import { getJournalStatistics, getWorkJournals } from './workJournals'

const adapter = apiClient.defaults.adapter
afterEach(() => { apiClient.defaults.adapter = adapter })

describe('工作日志只读请求', () => {
  it('按游标查齐同一天的日志，重复单号只保留一次，按提交时间倒排', async () => {
    const requests: AxiosRequestConfig[] = []
    apiClient.defaults.adapter = async config => {
      requests.push(config)
      const first = { id: 'one', submitted_at: 1 }
      const data = requests.length === 1
        ? { data: [first], next_cursor: 34 }
        : { data: [first, { id: 'two', submitted_at: 2 }], next_cursor: null }
      return { status: 200, statusText: 'OK', config, headers: {}, data }
    }
    const signal = new AbortController().signal
    const date = '2026-12-12'
    expect((await getWorkJournals(date, signal)).map(row => row.id)).toEqual(['two', 'one'])
    expect(requests.map(r => r.params)).toEqual([{ date, cursor: 0 }, { date, cursor: 34 }])
    expect(requests.every(r => r.method === 'get' && r.url === '/api/v1/wecom/journals/' && r.signal === signal)).toBe(true)
  })

  it('统计只按当日与指定模板读取，未汇总不会补零', async () => {
    apiClient.defaults.adapter = async config => {
      expect(config.url).toBe('/api/v1/wecom/journals/statistics/')
      expect(config.params).toEqual({ date: '2026-12-12', template_id: 'journal' })
      return { status: 200, statusText: 'OK', config, headers: {}, data: { data: [] } }
    }
    expect(await getJournalStatistics('2026-12-12', 'journal', new AbortController().signal)).toEqual([])
  })
})
