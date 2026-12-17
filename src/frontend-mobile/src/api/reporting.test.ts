import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReportingScope } from '@/types/reporting'
const client = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/utils/request', () => ({ apiClient: client }))
import { createWorkReport, fetchReportingContext, fetchReportingScheme, fetchWorkReports } from './reporting'

const scope: ReportingScope = { schedule_product_id: 'schedule-product', workshop_id: 'workshop', craft_id: 'craft', plan_category: 'METAL' }
beforeEach(() => vi.resetAllMocks())

describe('报工真实接口契约', () => {
  it('上下文使用work_report权限用途，工价包含排产产品限制累计范围', async () => {
    client.get.mockResolvedValueOnce({ data: { data: { schedule_product: { id: 'schedule-product' }, employees: [], workshops: [], crafts: [] } } })
    await fetchReportingContext(scope.schedule_product_id)
    expect(client.get).toHaveBeenLastCalledWith('/api/v1/workshop-reporting/context/', expect.objectContaining({ params: { schedule_product_id: 'schedule-product', purpose: 'work_report' } }))
    client.get.mockResolvedValueOnce({ data: { data: { id: 'scheme', status: 'APPROVED', revision: 1, product_line_id: 'product', workshop: { id: 'workshop' }, scope_craft: { id: 'craft' }, lines: [] } } })
    await fetchReportingScheme(scope, 'product', '2026-10-31')
    expect(client.get).toHaveBeenLastCalledWith('/api/v1/workshop-reporting/work-reports/price-context/', expect.objectContaining({ params: { product_line_id: 'product', schedule_product_id: 'schedule-product', workshop_id: 'workshop', craft_id: 'craft', production_date: '2026-10-31' } }))
  })
  it.each(['CUTTING', 'SEWING', 'ASSEMBLY'] as const)('从另一颜色进入 %s 整单工价时核对排产归属、车间和工艺', async category => {
    const taskScope = { ...scope, plan_category: category }
    const scheme = { id: 'scheme', status: 'APPROVED', revision: 1, product_line_id: 'red-line', schedule_product_id: 'red',
      task_member_ids: ['red', scope.schedule_product_id], workshop: { id: 'workshop' },
      scope_craft: { id: 'craft', plan_category: category }, lines: [] }
    client.get.mockResolvedValue({ data: { data: scheme } })
    await expect(fetchReportingScheme(taskScope, 'blue-line', '2026-10-31')).resolves.toEqual(scheme)
    for (const invalid of [
      { ...taskScope, schedule_product_id: 'other' }, { ...taskScope, workshop_id: 'other' }, { ...taskScope, craft_id: 'other' },
      { ...taskScope, schedule_product_id: 'red' }, scope,
    ]) {
      await expect(fetchReportingScheme(invalid, 'blue-line', '2026-10-31')).rejects.toThrow('适用工价信息不完整')
    }
    client.get.mockResolvedValueOnce({ data: { data: { ...scheme, task_member_ids: [scope.schedule_product_id] } } })
    await expect(fetchReportingScheme(taskScope, 'blue-line', '2026-10-31')).rejects.toThrow('适用工价信息不完整')
  })
  const taskFilter = { production_task_id: 'task', workshop_id: 'workshop', plan_category: 'METAL' as const, craft_id: 'craft' }
  it('记录请求始终带任务单、车间与工艺范围及服务端分页', async () => {
    client.get.mockResolvedValue({ data: { data: [], meta: { page: 2, total: 25, total_pages: 2 } } })
    await fetchWorkReports(taskFilter, 2)
    expect(client.get).toHaveBeenLastCalledWith('/api/v1/workshop-reporting/work-reports/', expect.objectContaining({ params: { production_task_id: 'task', workshop_id: 'workshop', plan_category: 'METAL', craft_id: 'craft', page: 2, page_size: 20 } }))
  })
  it('计划全部工艺查询省略craft_id，但保留计划分类和车间边界', async () => {
    client.get.mockResolvedValue({ data: { data: [], meta: { page: 1, total: 0, total_pages: 0 } } })
    const { craft_id: _craft, ...planScope } = taskFilter
    await fetchWorkReports(planScope, 1)
    expect(client.get).toHaveBeenLastCalledWith('/api/v1/workshop-reporting/work-reports/', expect.objectContaining({ params: { production_task_id: 'task', workshop_id: 'workshop', plan_category: 'METAL', page: 1, page_size: 20 } }))
  })
  it('缺少服务端保存结果时不显示假成功', async () => {
    client.post.mockResolvedValue({ data: {} })
    await expect(createWorkReport({ client_request_id: 'request', production_date: '2026-10-31', schedule_product_id: 'product', scheme_id: 'scheme', scheme_revision: 1, confirm_plan_completion: false, lines: [] })).rejects.toThrow('未收到报工结果')
  })
})
