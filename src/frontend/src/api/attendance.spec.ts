import { afterEach, describe, expect, it } from 'vitest'
import { apiClient } from './request'
import { getAttendanceRules } from './attendance'

const originalAdapter = apiClient.defaults.adapter
afterEach(() => { apiClient.defaults.adapter = originalAdapter })

describe('考勤API请求边界', () => {
  it('按指定月份查询考勤规则并解包响应', async () => {
    const rules = { rules: [], fetched_at: '2026-10-20T00:00:00Z' }
    const signal = new AbortController().signal
    apiClient.defaults.adapter = async config => {
      expect(config.url).toBe('/api/v1/attendance/rules/')
      expect(config.method).toBe('get')
      expect(config.params).toEqual({ month: '2026-09' })
      expect(config.signal).toBe(signal)
      return { status: 200, statusText: 'OK', config, headers: {}, data: { data: rules } }
    }
    expect(await getAttendanceRules('2026-09', signal)).toEqual(rules)
  })
})
