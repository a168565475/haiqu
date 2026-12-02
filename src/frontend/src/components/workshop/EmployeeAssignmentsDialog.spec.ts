import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus, { ElSelect } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AssignmentEmployee, AssignmentOperation, EmployeeAssignmentBoard } from '@/types/employeeAssignments'
import type { PlanCategory } from '@/types/productionScheduling'
import EmployeeAssignmentsDialog from './EmployeeAssignmentsDialog.vue'

const http = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }))
vi.mock('@/api/request', () => ({ apiClient: http }))
const path = '/api/v1/workshop-reporting/employee-assignments/'
const operation: AssignmentOperation = {
  schedule_product_id: 'product-1', task_number: 'SC-001', product_name: '折叠椅',
  order_quantity: '240', order_unit: '把', workshop_id: 'shop', work_item_id: 'item-1',
  operation_name: '装配', display_name: '椅背', required_quantity: '480', reported_quantity: '90',
  unit: '次', status: 'IN_PROGRESS', status_display: '进行中',
}
const otherProduct = { ...operation, schedule_product_id: 'product-2', task_number: 'SC-002', product_name: '折叠床' }
const completed = { ...operation, work_item_id: 'finished', status: 'COMPLETED' as const,
  status_display: '工序已完成', operation_name: '缝制', employee_quantity: '17', production_line: null }
const people: AssignmentEmployee[] = [
  { id: 'emp-a', name: '张师傅', workshop_id: 'shop', workshop_name: '装配车间', can_manage: true, etag: '"v1-a"', assignments: [] },
  { id: 'emp-b', name: '李师傅', workshop_id: 'shop', workshop_name: '装配车间', can_manage: true, etag: '"v1-b"', assignments: [] },
]
const board: EmployeeAssignmentBoard = { employees: people, products: [operation, otherProduct], has_more_products: false, operations: [] }
const wrap = (data: EmployeeAssignmentBoard) => ({ data: { data } })
const wrappers: VueWrapper[] = []
function mountDialog(category: PlanCategory = 'ASSEMBLY', planCategories?: PlanCategory[]) {
  const wrapper = mount(EmployeeAssignmentsDialog, {
    props: { modelValue: true, category, planCategories },
    global: { plugins: [ElementPlus], stubs: { AppWindowDialog: {
      props: ['modelValue'], template: '<section v-if="modelValue"><slot/><slot name="footer"/></section>',
    } } },
  })
  wrappers.push(wrapper)
  return wrapper
}
const button = (wrapper: VueWrapper, name: string) => wrapper.findAll('button').find(item => item.text().startsWith(name))!
async function addOperations(wrapper: VueWrapper, product: string, ids: string[]) {
  const [productSelect, operationSelect] = wrapper.findAllComponents(ElSelect)
  productSelect!.vm.$emit('update:modelValue', product)
  productSelect!.vm.$emit('change', product)
  await flushPromises()
  for (const id of ids) operationSelect!.vm.$emit('update:modelValue', id)
  await flushPromises()
}
beforeEach(() => {
  vi.resetAllMocks()
  http.get.mockImplementation((_url: string, { params }: { params: { schedule_product_id?: string } }) => {
    const selected = params.schedule_product_id === 'product-2' ? otherProduct : operation
    return Promise.resolve(wrap({ ...board, operations: [selected, { ...selected, work_item_id: 'item-2', display_name: '椅腿' }] }))
  })
  http.put.mockResolvedValue({ status: 204 })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('作业计划员工派工', () => {
  it('只有当前产品的可派工序都已保存时才标出任务单', async () => {
    const saved = { ...operation, employee_quantity: '0', production_line: null }
    http.get.mockResolvedValue(wrap({ ...board, employees: [{ ...people[0]!, assignments: [saved] }], operations: [operation] }))
    const wrapper = mountDialog('METAL')
    await flushPromises()
    await wrapper.get('[aria-label="调整张师傅的派工"]').trigger('click')
    const marker = '[data-saved-assignment-task]'
    expect(wrapper.find(marker).exists()).toBe(false)
    await addOperations(wrapper, operation.schedule_product_id, [])
    expect(wrapper.get(marker).attributes('data-saved-assignment-task')).toBe(operation.task_number)
    expect(button(wrapper, '保存派工').attributes('disabled')).toBeDefined()
    await button(wrapper, '移除').trigger('click')
    expect(wrapper.find(marker).exists()).toBe(false)
    expect(http.put).not.toHaveBeenCalled()
  })

  it('合并已授权的裁剪和车缝，按原来正在做的类别打开，分开保存两边的改动', async () => {
    const sewing = { ...operation, work_item_id: 'sew', operation_name: '车缝上边', employee_quantity: '5', production_line: null }
    http.get.mockImplementation((_url: string, { params }: { params: { category: PlanCategory; schedule_product_id?: string } }) => {
      const isSewing = params.category === 'SEWING'
      return Promise.resolve(wrap({ ...board, employees: [{ ...people[0]!, etag: isSewing ? '"sew"' : '"cut"',
        assignments: isSewing ? [sewing] : [{ ...completed, operation_name: '裁片加工' }] }], operations: [otherProduct] }))
    })
    const wrapper = mountDialog('CUTTING', ['CUTTING', 'SEWING'])
    await flushPromises()
    expect(wrapper.get('tbody').findAll('tr').map(row => row.text())).toEqual([
      expect.stringContaining('车缝上边'), expect.stringContaining('裁片加工'),
    ])
    expect(wrapper.get('tbody').text()).not.toContain('未派工')
    await wrapper.get('[aria-label="调整张师傅的派工"]').trigger('click')
    expect(button(wrapper, '车缝').attributes('aria-pressed')).toBe('true')
    await button(wrapper, '移除').trigger('click')
    await button(wrapper, '裁剪').trigger('click')
    await addOperations(wrapper, 'product-2', ['item-1'])
    await button(wrapper, '车缝').trigger('click')
    expect(wrapper.text()).toContain('尚未选择工序')
    await button(wrapper, '保存派工').trigger('click')
    await flushPromises()
    expect(http.put).toHaveBeenCalledExactlyOnceWith(path, { category: 'SEWING', changes: [{ employee_id: 'emp-a', etag: '"sew"',
      remove: [{ schedule_product_id: 'product-1', work_item_id: 'sew' }], add: [] }] }, { headers: { 'If-Match': '"sew"' } })
    expect(button(wrapper, '裁剪').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('[aria-label="调整派工明细"]').text()).toContain('SC-002')
    await button(wrapper, '保存派工').trigger('click')
    await flushPromises()
    expect(http.put).toHaveBeenLastCalledWith(path, { category: 'CUTTING', changes: [{ employee_id: 'emp-a', etag: '"cut"',
      add: [{ schedule_product_id: 'product-2', work_item_id: 'item-1' }], remove: [] }] }, { headers: { 'If-Match': '"cut"' } })
  })

  it('裁剪单类别授权仅读裁剪；读取失败准确显示后台迁移提示', async () => {
    http.get.mockRejectedValueOnce({ isAxiosError: true, response: { status: 409,
      data: { error: { code: 'DATABASE_MIGRATION_REQUIRED', message: '请先完成员工派工数据库迁移，再查看或调整派工。' } } } })
    const wrapper = mountDialog('CUTTING', ['CUTTING'])
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('员工派工数据库迁移')
    expect(wrapper.find('table').exists()).toBe(false)
    await button(wrapper, '重新加载').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('裁剪未派工')
    expect(http.get.mock.calls.map(call => call[1].params.category)).toEqual(['CUTTING', 'CUTTING'])
  })

  it('按员工展示已完成的作业和未派工者，数量分别使用订单和工序单位', async () => {
    http.get.mockResolvedValueOnce(wrap({ ...board, employees: [
      { ...people[0]!, can_manage: false, assignments: [completed] }, people[1]!,
    ] }))
    const wrapper = mountDialog()
    await flushPromises()
    const table = wrapper.get('table[aria-label="员工派工明细"]').text()
    for (const value of ['SC-001', '折叠椅', '缝制 · 椅背', '240 把', '480 次', '17 次', '工序已完成', '李师傅', '未派工']) expect(table).toContain(value)
    expect(wrapper.find('[aria-label="调整张师傅的派工"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label="调整李师傅的派工"]').exists()).toBe(true)
  })

  it('多位员工可一次分配两单多工序，装配线按每位员工保存', async () => {
    const wrapper = mountDialog()
    await flushPromises()
    await wrapper.get('[aria-label="选择张师傅"]').setValue(true)
    await wrapper.get('[aria-label="选择李师傅"]').setValue(true)
    await button(wrapper, '给所选员工派工').trigger('click')
    await addOperations(wrapper, 'product-1', ['item-1', 'item-2'])
    await addOperations(wrapper, 'product-2', ['item-1'])
    expect(button(wrapper, '保存派工').attributes('disabled')).toBeDefined()
    const rows = wrapper.get('table[aria-label="调整派工明细"]').findAll('tbody tr')
    expect(rows).toHaveLength(6)
    for (const row of rows) {
      const field = row.get('[role="combobox"][aria-label="装配线"]')
      await row.get('.el-select__wrapper').trigger('click')
      const menu = document.getElementById(field.attributes('aria-controls')!)!
      const options = [...menu.querySelectorAll<HTMLElement>('[role="option"]')]
      expect(options.map(option => option.textContent?.trim())).toEqual(['1 线', '2 线', '3 线'])
      options[row.get('td').text() === '张师傅' ? 0 : 1]!.click()
      await flushPromises()
    }
    await button(wrapper, '保存派工').trigger('click')
    await flushPromises()
    expect(http.put).toHaveBeenCalledExactlyOnceWith(path, { category: 'ASSEMBLY',
      changes: people.map((employee, i) => ({ employee_id: employee.id, etag: employee.etag, remove: [], add: [
        { schedule_product_id: 'product-1', work_item_id: 'item-1', production_line: i + 1 },
        { schedule_product_id: 'product-1', work_item_id: 'item-2', production_line: i + 1 },
        { schedule_product_id: 'product-2', work_item_id: 'item-1', production_line: i + 1 },
      ] })),
    }, { headers: { 'If-Match': '"v1-a", "v1-b"' } })
    expect(wrapper.find('table[aria-label="员工派工明细"]').exists()).toBe(true)
  })

  it('取消分配只提交明确移除的进行中工序，失败后保留编辑', async () => {
    http.get.mockResolvedValueOnce(wrap({ ...board, employees: [{
      ...people[0]!, assignments: [completed, { ...operation, employee_quantity: '73', production_line: 2 }],
    }] }))
    http.put.mockRejectedValueOnce(new Error('连接中断'))
    const wrapper = mountDialog()
    await flushPromises()
    await wrapper.get('[aria-label="调整张师傅的派工"]').trigger('click')
    expect(wrapper.findAll('button').filter(item => item.text() === '移除')).toHaveLength(1)
    await button(wrapper, '移除').trigger('click')
    await button(wrapper, '保存派工').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('重试')
    expect(wrapper.get('table[aria-label="调整派工明细"]').text()).toContain('工序已完成')
    await button(wrapper, '保存派工').trigger('click')
    await flushPromises()
    expect(http.put).toHaveBeenLastCalledWith(path, { category: 'ASSEMBLY', changes: [{
      employee_id: 'emp-a', etag: '"v1-a"', add: [], remove: [{ schedule_product_id: 'product-1', work_item_id: 'item-1' }],
    }] }, { headers: { 'If-Match': '"v1-a"' } })
  })

  it('切换车间时忽略上一个车间晚到的数据', async () => {
    let deliverOld!: (value: ReturnType<typeof wrap>) => void
    http.get.mockReturnValueOnce(new Promise(resolve => { deliverOld = resolve }))
    http.get.mockResolvedValueOnce(wrap({ ...board, employees: [{ ...people[1]!, name: '新车间员工' }] }))
    const wrapper = mountDialog('METAL')
    await wrapper.setProps({ category: 'CUTTING' })
    await flushPromises()
    deliverOld(wrap(board))
    await flushPromises()
    expect(wrapper.text()).toContain('新车间员工')
    expect(wrapper.text()).not.toContain('张师傅')
  })
})
