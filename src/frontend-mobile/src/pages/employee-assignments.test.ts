import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AssignmentEmployee, EmployeeAssignment, EmployeeAssignmentBoard } from '@/types/employeeAssignments'
import EmployeeAssignments from './employee-assignments.vue'

const api = vi.hoisted(() => ({ fetchEmployeeAssignmentBoards: vi.fn() }))
const auth = vi.hoisted(() => ({ hasPermission: vi.fn(), generation: 1 }))
vi.mock('@/api/employeeAssignments', () => api)
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }))

const current: EmployeeAssignment = {
  schedule_product_id: 'chair', task_number: 'SC-001', product_name: '折叠椅 · 60*117*85 · 红色',
  product_base_name: '折叠椅', product_specification: '60*117*85', product_color: '红色', order_quantity: '100.000', order_unit: '把',
  workshop_id: 'assembly', work_item_id: 'assemble', operation_name: '装配', display_name: '安装椅背', required_quantity: '200.00',
  reported_quantity: '94', unit: '次', employee_quantity: '23.000', production_line: 1,
  status: 'IN_PROGRESS', status_display: '进行中',
}
const finished: EmployeeAssignment = {
  ...current, schedule_product_id: 'bed', task_number: 'SC-002', product_name: '折叠床',
  product_base_name: '折叠床', product_specification: '', product_color: '', order_quantity: '80', order_unit: '张',
  required_quantity: '80', employee_quantity: '40', production_line: 2, status: 'COMPLETED', status_display: '订单已完成',
}
const first: AssignmentEmployee = {
  id: 'one', name: '张师傅', workshop_id: 'assembly', workshop_name: '装配车间', etag: '"one"', can_manage: true,
  assignments: [finished, current],
}
const second: AssignmentEmployee = { ...first, id: 'two', name: '李师傅', etag: '"two"', assignments: [] }
const readOnly: AssignmentEmployee = { ...second, id: 'three', name: '王师傅', etag: '"three"', can_manage: false }
function board(employees: AssignmentEmployee[]): EmployeeAssignmentBoard {
  return { employees, products: [], operations: [], has_more_products: false }
}
const editorStub = {
  name: 'EmployeeAssignmentEditor', props: ['categories', 'people', 'boards'], emits: ['saved', 'close'],
  template: '<section aria-label="派工编辑"/>',
}
let wrapper: VueWrapper
async function open() {
  wrapper = mount(EmployeeAssignments, { global: { stubs: {
    WorkbenchBackButton: true,
    EmployeeAssignmentEditor: editorStub,
  } } })
  await flushPromises()
}
function button(label: string) {
  return wrapper.findAll('button').find(item => item.text() === label)!
}
beforeEach(() => {
  vi.resetAllMocks()
  auth.hasPermission.mockReturnValue(true)
  api.fetchEmployeeAssignmentBoards.mockResolvedValue({ ASSEMBLY: board([first, second, readOnly]) })
})
afterEach(() => wrapper?.unmount())

describe('手机端员工派工总览', () => {
  it('每道工序两行四格且无表头，上排任务产品规格颜色与下排工序和数量对齐', async () => {
    api.fetchEmployeeAssignmentBoards.mockResolvedValueOnce({
      ASSEMBLY: board([first, second, { ...readOnly, assignments: [{ ...current, employee_quantity: '16' }] }]),
    })
    await open()
    expect(wrapper.findAll('table')).toHaveLength(2)
    const group = wrapper.get('section[aria-label="张师傅"]')
    expect(group.get('.employee-name').text()).toBe('张师傅')
    const table = group.get('table[aria-label="张师傅的工序"]')
    expect(table.findAll('thead th').filter(header => header.isVisible())).toHaveLength(0)
    const jobs = table.findAll('tbody')
    expect(jobs.map(job => {
      const rows = job.findAll('tr')
      expect(rows).toHaveLength(2)
      return rows.map((row, index) => {
        const cells = row.findAll('td')
        expect(cells).toHaveLength(4)
        expect(cells.every(cell => cell.element.colSpan === 1)).toBe(true)
        expect(cells.map(cell => cell.attributes('aria-label'))).toEqual(index === 0
          ? ['生产任务单号', '产品', '规格', '颜色'] : ['工序 / 产线', '订单要求', '工序总需', '本人已完成'])
        return cells.map(cell => cell.text().replace(/\s+/g, ''))
      })
    })).toEqual([
      [['SC-001', '折叠椅', '60*117*85', '红色'],
        ['装配1线', '100把', '200次', '23次进行中']],
      [['SC-002', '折叠床', '—', '—'],
        ['装配2线', '80张', '80次', '40次订单已完成']],
    ])
    const unassigned = wrapper.get('section[aria-label="李师傅"]')
    expect(unassigned.get('.employee-name').text()).toContain('未派工')
    expect(unassigned.find('table').exists()).toBe(false)
    expect(group.find('[aria-label="调整张师傅的派工"]').exists()).toBe(true)
    expect(unassigned.find('[aria-label="派工给李师傅"]').exists()).toBe(true)
    const other = wrapper.get('section[aria-label="王师傅"]')
    expect(other.get('.employee-name').text()).toBe('王师傅')
    expect(other.get('table[aria-label="王师傅的工序"]').get('tbody tr:last-child td:last-child').text().replace(/\s+/g, '')).toBe('16次进行中')
    expect(other.find('button').exists()).toBe(false)
  })

  it('员工行与批量操作把明确选中的员工带入派工编辑', async () => {
    await open()
    await wrapper.get('[aria-label="调整张师傅的派工"]').trigger('click')
    let editor = wrapper.getComponent({ name: 'EmployeeAssignmentEditor' })
    expect(editor.props('people').map((person: AssignmentEmployee) => person.id)).toEqual(['one'])
    editor.vm.$emit('close')
    await flushPromises()
    await button('批量派工').trigger('click')
    await wrapper.get('input[aria-label="选择张师傅"]').setValue(true)
    await wrapper.get('input[aria-label="选择李师傅"]').setValue(true)
    expect(wrapper.find('input[aria-label="选择王师傅"]').exists()).toBe(false)
    await wrapper.findAll('button').find(item => item.text().startsWith('下一步'))!.trigger('click')
    editor = wrapper.getComponent({ name: 'EmployeeAssignmentEditor' })
    expect(editor.props('people').map((person: AssignmentEmployee) => person.id).sort()).toEqual(['one', 'two'])
  })

  it('共用车间的裁剪和车缝合并成一个员工分组，跨类别的进行中工序排在已完成前面', async () => {
    const person = { ...first, workshop_id: 'sewing', workshop_name: '裁缝车间' }
    api.fetchEmployeeAssignmentBoards.mockResolvedValueOnce({
      CUTTING: board([{ ...person, assignments: [{ ...finished, operation_name: '裁剪', production_line: null }] }]),
      SEWING: board([{ ...person, assignments: [{ ...current, operation_name: '车缝', production_line: null }] }]),
    })
    await open()
    const groups = wrapper.findAll('section[aria-label="张师傅"]')
    expect(groups).toHaveLength(1)
    expect(groups[0]!.findAll('tbody').map(job => job.get('td[aria-label="本人已完成"]').text())).toEqual([
      expect.stringContaining('进行中'), expect.stringContaining('订单已完成'),
    ])
    await wrapper.get('[aria-label="调整张师傅的派工"]').trigger('click')
    expect(wrapper.getComponent({ name: 'EmployeeAssignmentEditor' }).props('categories')).toEqual(['CUTTING', 'SEWING'])
  })

  it('只查看人员可以查看记录，未有派工查看权限时不请求车间数据', async () => {
    api.fetchEmployeeAssignmentBoards.mockResolvedValueOnce({ ASSEMBLY: board([{ ...first, can_manage: false }]) })
    await open()
    expect(wrapper.text()).toContain('SC-001')
    expect(wrapper.text()).not.toContain('批量派工')
    expect(wrapper.find('[aria-label="调整张师傅的派工"]').exists()).toBe(false)
    wrapper.unmount()
    api.fetchEmployeeAssignmentBoards.mockClear()
    auth.hasPermission.mockReturnValue(false)
    await open()
    expect(api.fetchEmployeeAssignmentBoards).not.toHaveBeenCalled()
    expect(wrapper.find('table').exists()).toBe(false)
  })
})
