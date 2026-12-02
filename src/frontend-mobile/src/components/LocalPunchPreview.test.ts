import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LocalPunchPreview from './LocalPunchPreview.vue'

const api = vi.hoisted(() => ({ fetchEmployeeAssignmentBoards: vi.fn() }))
const auth = vi.hoisted(() => ({ generation: 1, hasPermission: vi.fn() }))
const localApi = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/api/employeeAssignments', () => api)
vi.mock('@/utils/request', () => ({ apiClient: localApi }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }))
vi.mock('../pages/attendance/punch.vue', () => ({ default: {
  name: 'Punch', props: ['preview'], emits: ['exit-preview'], template: '<button @click="$emit(\'exit-preview\')">返回</button>',
} }))

const job = { schedule_product_id: 'chair', work_item_id: 'assemble', status: 'IN_PROGRESS',
  operation_name: '装配', task_number: 'SC001', product_name: '椅子 · 60×117×85 · 红色（第2行）', unit: '次', display_name: '组装',
  product_base_name: '椅子', product_color: '红色', product_line_number: 2,
  required_quantity: '100', reported_quantity: '75', employee_quantity: '10', production_line: 2 }
const employee = { id: 'worker', name: '王师傅', workshop_name: '车缝', can_manage: true, assignments: [job] }
const empty = { ...employee, id: 'idle', name: '李师傅', assignments: [] }
const readOnly = { ...employee, id: 'other', name: '陈师傅', workshop_name: '裁切', can_manage: false }
const boards = { CUTTING: { employees: [empty, employee, readOnly] }, SEWING: { employees: [employee] } }

beforeEach(() => {
  vi.resetAllMocks()
  auth.hasPermission.mockReturnValue(true)
  api.fetchEmployeeAssignmentBoards.mockResolvedValue(boards)
})

describe('员工报工本地体验', () => {
  it('按人合并名单，使用该员工的实际派工与版本保存，重试沿用同一请求号', async () => {
    const wrapper = mount(LocalPunchPreview)
    await flushPromises()
    expect(wrapper.findAll('option').map(item => item.text())).toEqual(['请选择员工', '车缝 · 王师傅', '车缝 · 李师傅（暂无进行中派工）'])
    await wrapper.get('select').setValue('worker')
    await wrapper.get('form').trigger('submit')
    const punch = wrapper.getComponent({ name: 'Punch' })
    const preview = punch.props('preview')
    expect(preview.employeeName).toBe('王师傅')
    const endpoint = '/api/v1/workshop-reporting/trial-employees/worker/punch-reports/'
    const assignments = [{ ...job, assignment_id: 'assigned-uuid', completed_quantity: '75' }]
    localApi.get.mockResolvedValueOnce({ data: { data: { assignments, etag: '"v1"' } } })
    expect(await preview.loadAssignments()).toEqual(assignments)
    expect(localApi.get).toHaveBeenCalledWith(endpoint, { signal: expect.any(AbortSignal) })
    const lines = [{ assignment_id: 'assigned-uuid', quantity: 3 }]
    localApi.post.mockRejectedValueOnce(new Error('网络中断'))
    await expect(preview.submitReports(lines)).rejects.toThrow('网络中断')
    const requestId = localApi.post.mock.calls[0][1].client_request_id
    localApi.post.mockResolvedValue({ data: { data: { count: 1 } } })
    await preview.submitReports(lines)
    expect(localApi.post).toHaveBeenLastCalledWith(endpoint, { client_request_id: requestId, report_lines: lines }, { headers: { 'If-Match': '"v1"' } })
    expect(requestId).toMatch(/^[\da-f-]{36}$/)
    localApi.get.mockResolvedValueOnce({ data: { data: { assignments: [], etag: '"v2"' } } })
    expect(await preview.loadAssignments()).toEqual([])
    localApi.post.mockResolvedValueOnce({ data: { data: { count: 0 } } })
    await preview.submitReports([])
    expect(localApi.post.mock.lastCall?.[1].client_request_id).not.toBe(requestId)
    await punch.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('select').element.value).toBe('worker')
    wrapper.unmount()
  })

  it('无权时不读取名单，空车间和读取失败时可刷新', async () => {
    auth.hasPermission.mockImplementation((permission: string) => permission !== 'workshop_reporting.add_workreport')
    const forbidden = mount(LocalPunchPreview)
    expect(forbidden.text()).toContain('报工提交权限')
    expect(api.fetchEmployeeAssignmentBoards).not.toHaveBeenCalled()
    forbidden.unmount()
    auth.hasPermission.mockReturnValue(true)
    api.fetchEmployeeAssignmentBoards.mockRejectedValueOnce(new Error('网络暂不可用'))
    const wrapper = mount(LocalPunchPreview)
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toBe('网络暂不可用')
    api.fetchEmployeeAssignmentBoards.mockResolvedValueOnce({ CUTTING: { employees: [readOnly] } })
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="status"]').text()).toContain('暂无可代报工的车间员工')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.get('select').element.options).toHaveLength(3)
    wrapper.unmount()
  })
})
