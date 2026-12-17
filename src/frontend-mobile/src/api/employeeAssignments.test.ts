import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchEmployeeAssignmentBoards, fetchEmployeeAssignments, saveEmployeeAssignments } from './employeeAssignments'
import { canViewEmployeeAssignments } from '@/utils/employeeAssignments'
import type { EmployeeAssignmentBoard } from '@/types/employeeAssignments'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }))
vi.mock('@/utils/request', () => ({ apiClient: http }))
const path = '/api/v1/workshop-reporting/employee-assignments/'
const board: EmployeeAssignmentBoard = { employees: [], products: [], operations: [], has_more_products: false }
const scopeDenied = { isAxiosError: true, response: { status: 403, data: { error: { code: 'PERMISSION_DENIED' } } } }

beforeEach(() => vi.resetAllMocks())

describe('手机员工派工接口', () => {
  it('查看报工与两种排产查看权限之一同时满足才可进入', () => {
    const report = 'workshop_reporting.view_workreport'
    const plan = 'production_scheduling.view_productionschedule'
    const allPlans = 'production_scheduling.view_all_productionschedule'
    for (const permissions of [[], [report], [plan], [allPlans]]) {
      expect(canViewEmployeeAssignments(permission => permissions.includes(permission))).toBe(false)
    }
    for (const permissions of [[report, plan], [report, allPlans]]) {
      expect(canViewEmployeeAssignments(permission => permissions.includes(permission))).toBe(true)
    }
  })

  it('只读取可见计划类别，并排除报工权限之外的车间', async () => {
    http.get.mockResolvedValueOnce({ data: { data: ['CUTTING', 'ASSEMBLY'] } })
      .mockResolvedValueOnce({ data: { data: board } }).mockRejectedValueOnce(scopeDenied)
    const signal = new AbortController().signal
    await expect(fetchEmployeeAssignmentBoards(signal)).resolves.toEqual({ CUTTING: board })
    expect(http.get.mock.calls).toEqual([
      ['/api/v1/production-schedule-items/categories/', { signal }],
      [path, { params: { by_task: true, category: 'CUTTING' }, signal }], [path, { params: { by_task: true, category: 'ASSEMBLY' }, signal }],
    ])
  })

  it('仅能查看全部排产时由派工接口逐类别判断权限', async () => {
    http.get.mockRejectedValueOnce(scopeDenied).mockRejectedValueOnce(scopeDenied)
      .mockResolvedValueOnce({ data: { data: board } }).mockResolvedValueOnce({ data: { data: board } })
      .mockRejectedValueOnce(scopeDenied)
    await expect(fetchEmployeeAssignmentBoards()).resolves.toEqual({ CUTTING: board, SEWING: board })
  })

  it('报工范围全被拒绝或任一车间读取异常时展示错误', async () => {
    http.get.mockResolvedValueOnce({ data: { data: ['METAL'] } }).mockRejectedValueOnce(scopeDenied)
    await expect(fetchEmployeeAssignmentBoards()).rejects.toBe(scopeDenied)
    const offline = new Error('无法连接')
    http.get.mockResolvedValueOnce({ data: { data: ['CUTTING', 'SEWING'] } })
      .mockResolvedValueOnce({ data: { data: board } }).mockRejectedValueOnce(offline)
    await expect(fetchEmployeeAssignmentBoards()).rejects.toBe(offline)
  })

  it('按任务搜索、取工序，批量保存逐人装配线与并发版本', async () => {
    http.get.mockResolvedValue({ data: { data: board } })
    await fetchEmployeeAssignments('ASSEMBLY', { search: 'SC-01' })
    await fetchEmployeeAssignments('ASSEMBLY', { schedule_product_id: 'product' })
    expect(http.get.mock.calls).toEqual([
      [path, { params: { by_task: true, category: 'ASSEMBLY', search: 'SC-01' }, signal: undefined }],
      [path, { params: { by_task: true, category: 'ASSEMBLY', schedule_product_id: 'product' }, signal: undefined }],
    ])
    const changes = ['one', 'two'].map((employee_id, index) => ({
      employee_id, etag: '"' + employee_id + '"', remove: [],
      add: [{ schedule_product_id: 'product', work_item_id: 'operation', production_line: index + 1 }],
    }))
    await saveEmployeeAssignments({ category: 'ASSEMBLY', changes })
    expect(http.put).toHaveBeenCalledWith(path, { category: 'ASSEMBLY', changes }, { headers: { 'If-Match': '"one", "two"' } })
  })
})
