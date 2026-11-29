import { beforeEach, describe, expect, it, vi } from 'vitest'
import { getPunchAssignments, submitPunch } from './attendancePunch'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/utils/request', () => ({ apiClient: http }))
beforeEach(() => vi.resetAllMocks())

describe('手机打卡接口', () => {
  it('读取本人派工，空数组有效，缺少名单或数量时拒绝继续', async () => {
    http.get.mockResolvedValueOnce({ data: { data: { assignments: [] } } })
      .mockResolvedValueOnce({ data: { data: {} } })
      .mockResolvedValueOnce({ data: { data: { assignments: [{ assignment_id: 'incomplete' }] } } })
    await expect(getPunchAssignments()).resolves.toEqual([])
    expect(http.get).toHaveBeenCalledExactlyOnceWith('/api/v1/workshop-reporting/my-punch-assignments/')
    await expect(getPunchAssignments()).rejects.toThrow('派工清单不完整')
    await expect(getPunchAssignments()).rejects.toThrow('派工清单不完整')
  })
  it('上班只传时段和定位，下班传各派工数量与原版本，空清单显式传 []', async () => {
    const position = { latitude: 29, longitude: 120 }
    const receipt = { location: '厂区', time: '2026-11-29T09:00:00+08:00' }
    const endpoint = '/api/v1/attendance/punch/', options = { headers: { 'If-Match': '"etag"' } }
    http.post.mockResolvedValue({ data: { data: receipt } })
    await expect(submitPunch(position, '"etag"', 'morning')).resolves.toEqual(receipt)
    expect(http.post).toHaveBeenLastCalledWith(endpoint, { ...position, shift: 'morning' }, options)
    const lines = [{ assignment_id: 'a', quantity: 0 }, { assignment_id: 'b', quantity: 24 }]
    await submitPunch(position, '"etag"', 'evening', lines)
    expect(http.post).toHaveBeenLastCalledWith(endpoint, { ...position, shift: 'evening', report_lines: lines }, options)
    await submitPunch(position, '"etag"', 'evening', [])
    expect(http.post).toHaveBeenLastCalledWith(endpoint, { ...position, shift: 'evening', report_lines: [] }, options)
  })
})
