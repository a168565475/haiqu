import { afterEach, describe, expect, it } from 'vitest'
import type { AxiosRequestConfig } from 'axios'
import { apiClient } from './request'
import { getJournalDay, getJournalStatistics, getWorkJournals } from './workJournals'

const adapter = apiClient.defaults.adapter
afterEach(() => { apiClient.defaults.adapter = adapter })

describe('ERP 保存的工作日志', () => {
  const date = '2026-12-12'
  const signal = new AbortController().signal
  const saved = { saved_at: '2026-12-13T03:00:00Z', data: [{ id: 'one' }] }

  it('第一次先读 ERP，再用当日版本从企微更新，客户端不提交日志内容', async () => {
    const methods: string[] = []
    apiClient.defaults.adapter = async config => {
      methods.push(config.method!)
      expect(config.url).toBe('/api/v1/wecom/journals/day/')
      expect(config.signal).toBe(signal)
      if (config.method === 'get') {
        expect(config.params).toEqual({ date })
        return { status: 200, statusText: 'OK', config, headers: { etag: '"first"' }, data: { data: [], saved_at: null } }
      }
      expect(config.headers.get('If-Match')).toBe('"first"')
      expect(JSON.parse(config.data)).toEqual({ date })
      return { status: 200, statusText: 'OK', config, headers: { etag: '"v1"' }, data: saved }
    }
    expect(await getJournalDay(date, signal)).toEqual({ ...saved, etag: '"v1"' })
    expect(methods).toEqual(['get', 'post'])
  })

  it('保存过的有记录日和空日均只读 ERP，主动刷新才请求企微', async () => {
    const methods: string[] = []
    apiClient.defaults.adapter = async config => {
      methods.push(config.method!)
      if (config.method === 'post') expect(config.headers.get('If-Match')).toBe('"v1"')
      return { status: 200, statusText: 'OK', config, headers: { etag: '"v1"' },
        data: methods.length === 2 ? { ...saved, data: [] } : saved }
    }
    expect((await getJournalDay(date, signal)).data).toHaveLength(1)
    expect((await getJournalDay(date, signal)).data).toEqual([])
    expect((await getJournalDay(date, signal, '"v1"')).data).toHaveLength(1)
    expect(methods).toEqual(['get', 'get', 'post'])
  })

  it('并发更新发生冲突只重新读取 ERP 一次，普通读取错误不视为成功', async () => {
    const methods: string[] = []
    apiClient.defaults.adapter = async config => {
      methods.push(config.method!)
      if (config.method === 'post') throw { isAxiosError: true, response: { status: methods.length === 1 ? 412 : 502 } }
      return { status: 200, statusText: 'OK', config, headers: { etag: '"v2"' }, data: saved }
    }
    expect((await getJournalDay(date, signal, '"v1"')).etag).toBe('"v2"')
    await expect(getJournalDay(date, signal, '"v2"')).rejects.toMatchObject({ response: { status: 502 } })
    expect(methods).toEqual(['post', 'get', 'post'])
  })
})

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
