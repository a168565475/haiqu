import { DOMWrapper, flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import EmployeeAssignmentEditor from './EmployeeAssignmentEditor.vue'
import type { AssignmentEmployee, AssignmentOperation, EmployeeAssignmentBoard } from '@/types/employeeAssignments'
import { fetchEmployeeAssignments, saveEmployeeAssignments } from '@/api/employeeAssignments'

vi.mock('@/api/employeeAssignments', () => ({ fetchEmployeeAssignments: vi.fn(), saveEmployeeAssignments: vi.fn() }))
const fetch = vi.mocked(fetchEmployeeAssignments)
const save = vi.mocked(saveEmployeeAssignments)
const operation: AssignmentOperation = {
  schedule_product_id: 'product-chair', task_number: 'SC-1', product_name: '折叠椅', order_quantity: '10', order_unit: '把',
  product_base_name: '折叠椅', product_specification: '', product_color: '',
  work_item_id: 'op-a', workshop_id: 'shop', operation_name: '装配', display_name: '椅背', required_quantity: '20',
  reported_quantity: '0', unit: '次', status: 'IN_PROGRESS', status_display: '进行中',
}
const other = { ...operation, schedule_product_id: 'product-bed', task_number: 'SC-2', product_name: '折叠床', product_base_name: '折叠床', display_name: '床架' }
const chairLeg = { ...operation, work_item_id: 'op-b', display_name: '椅腿' }
const people: AssignmentEmployee[] = ['张', '李'].map(name => ({
  id: name, name, workshop_id: 'shop', workshop_name: '装配车间', can_manage: true, etag: name, assignments: [],
}))
const board: EmployeeAssignmentBoard = { employees: people, products: [operation], has_more_products: true, operations: [] }
let wrapper: VueWrapper
const body = new DOMWrapper(document.body)
const button = (text: string) => body.findAll('button').find(item => item.isVisible() && item.text() === text)!
async function addProduct(op: AssignmentOperation) {
  await body.findAll('button').find(item => item.text().includes(op.task_number))!.trigger('click')
  await flushPromises()
  for (const box of body.findAll('label.operation input')) await box.setValue(true)
  await button('加入派工').trigger('click')
}
beforeEach(() => {
  vi.resetAllMocks()
  fetch.mockImplementation(async (_category, args) => ({
    ...board, products: [other], operations: args?.schedule_product_id === other.schedule_product_id ? [other] : [operation, chairLeg],
  }))
  save.mockResolvedValue(undefined)
})
afterEach(() => { wrapper?.unmount(); document.body.innerHTML = '' })

describe('手机员工派工编辑', () => {
  it.each([1, null])('多人都派好工并选好装配线时标出任务单（第二人的产线 %s）', async line => {
    const staff = people.map((person, index) => ({ ...person, assignments: [
      { ...operation, employee_quantity: '0', production_line: index === 0 ? 1 : line },
    ] }))
    fetch.mockResolvedValue({ ...board, operations: [operation] })
    wrapper = mount(EmployeeAssignmentEditor, { props: {
      people: staff, categories: ['ASSEMBLY'], boards: { ASSEMBLY: { ...board, employees: staff } },
    }, attachTo: document.body })
    await flushPromises()
    await button('添加工序').trigger('click')
    await body.get('.assignment-editor button.product').trigger('click')
    await flushPromises()
    const task = body.get('.assignment-editor .editor-body p')
    expect(task.attributes('data-saved-assignment-task')).toBe(line ? operation.task_number : undefined)
    expect(button('加入派工').attributes('disabled')).toBeDefined()
    expect(save).not.toHaveBeenCalled()
  })

  it('选择两人、搜索第二单、逐人从弹层选择装配线，最后一次保存所有安排', async () => {
    wrapper = mount(EmployeeAssignmentEditor, { props: { people, categories: ['ASSEMBLY'], boards: { ASSEMBLY: board } }, attachTo: document.body })
    await flushPromises()
    await addProduct(operation)
    await button('添加工序').trigger('click')
    await body.get('[type="search"]').setValue('SC-2')
    await body.get('form').trigger('submit')
    await flushPromises()
    expect(fetch).toHaveBeenCalledWith('ASSEMBLY', { search: 'SC-2' })
    await addProduct(other)
    expect(button('保存派工').attributes('disabled')).toBeDefined()
    for (const row of body.get('table').findAll('tbody tr')) {
      await row.get('.line').trigger('click')
      const line = row.get('td').text() === '张' ? 1 : 2
      await button(line + ' 线').trigger('click')
      await flushPromises()
    }
    expect(save).not.toHaveBeenCalled()
    await button('保存派工').trigger('click')
    await flushPromises()
    expect(save).toHaveBeenCalledExactlyOnceWith({ category: 'ASSEMBLY',
      changes: people.map((person, index) => ({ employee_id: person.id, etag: person.etag, remove: [], add: [operation, chairLeg, other].map(op => ({
        schedule_product_id: op.schedule_product_id, work_item_id: op.work_item_id, production_line: index + 1,
      })) })) })
    expect(wrapper.emitted('saved')).toHaveLength(1)
  })

  it('已完成安排只读，两个类别分别保存，车缝失败后重试只提交车缝', async () => {
    const existing = { ...operation, employee_quantity: '5', production_line: null }
    const finished = { ...existing, work_item_id: 'done', status: 'COMPLETED' as const, status_display: '订单已完成' }
    const person = { ...people[0], assignments: [existing, finished] }
    wrapper = mount(EmployeeAssignmentEditor, { props: { people: [person], categories: ['CUTTING','SEWING'], boards: {
      CUTTING: { ...board, employees: [{ ...person, etag: 'cut' }] }, SEWING: { ...board, employees: [{ ...person, etag: 'sew' }] },
    } }, attachTo: document.body })
    await flushPromises()
    expect(body.get('table').findAll('tbody tr')[1]!.text()).toContain('订单已完成')
    expect(body.get('table').findAll('tbody tr')[1]!.find('button').exists()).toBe(false)
    await button('移除').trigger('click')
    await button('车缝').trigger('click')
    await button('移除').trigger('click')
    save.mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('读取超时'))
    await button('保存派工').trigger('click')
    await flushPromises()
    expect(body.get('[role="alert"]').text()).toContain('裁剪已保存')
    expect(button('裁剪').attributes('disabled')).toBeDefined()
    expect(wrapper.emitted('saved')).toBeUndefined()
    await button('保存派工').trigger('click')
    await flushPromises()
    expect(save.mock.calls.map(([input]) => [input.category, input.changes[0].etag, input.changes[0].remove])).toEqual(
      [['CUTTING','cut'],['SEWING','sew'],['SEWING','sew']].map(([category,etag]) => [
        category,etag,[{ schedule_product_id: operation.schedule_product_id, work_item_id: operation.work_item_id }],
      ]))
    expect(wrapper.emitted('saved')).toHaveLength(1)
  })
})
