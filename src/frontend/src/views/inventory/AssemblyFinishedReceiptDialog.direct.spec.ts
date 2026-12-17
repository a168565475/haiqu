import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { AxiosError } from 'axios'
import ElementPlus, { ElSelect } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { WarehouseReceiptBatch } from '@/types/finishedReceipts'
import AssemblyPlanPicker from './AssemblyPlanPicker.vue'
import AssemblyFinishedReceiptDialog from './AssemblyFinishedReceiptDialog.vue'

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), push: vi.fn() }))
vi.mock('@/api/request', () => ({ apiClient: api }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: api.push }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({
  user: { id: 7 }, initialized: true, identityReady: true, identityGeneration: 0, identityRequestGeneration: 0,
}) }))

const base = '/api/v1/assembly-finished-receipts/'
const planId = '86e0c84b-a809-4689-845b-806012ad342c'
const secondId = '254c11e6-8e10-4bc9-adb9-e30c9fa08b89'
const row = {
  schedule_product_id: planId, production_task_id: 'task-1', actual_color: '蓝色', receipt_date: '2026-09-29',
  task_number: 'SC-001', product_name: '测试椅', product_number: 'P-001', item_number: 'C-001', specification: '25×25',
  confirmed_received_total: 0, received_total: 0, pending_receipt: false, remaining_receivable: 10,
  order_maximum: 10, order_quantity: 10, unit_name: '张', etag: '"receipt-1"',
}
const options = {
  warehouses: [{ id: 'warehouse', warehouse_name: '成品仓', warehouse_type: 'FINISHED', status: 'ACTIVE' }],
  zones: [{ id: 'zone', warehouse: 'warehouse', zone_name: 'A区', status: 'ACTIVE' }],
  locations: ['A1', 'A2'].map(id => ({ id, zone: 'zone', warehouse_id: 'warehouse', location_number: id, status: 'ACTIVE' })),
}
const wrappers: VueWrapper[] = []
const settings = { plugins: [ElementPlus], stubs: {
  AppWindowDialog: { template: '<div v-if="modelValue"><slot/><slot name="footer"/></div>', props: ['modelValue'] },
} }
const result = (data: unknown) => ({ data: { data } })
function preview(override: Record<string, unknown> = {}) {
  api.get.mockImplementation((path: string) => {
    if (path === base + 'warehouse-preview/') return result({ ...row, ...override })
    if (path === '/api/v1/finished-goods-inventory/options/') return result(options)
    throw new Error('意外路径 ' + path)
  })
}
async function open() {
  const wrapper = mount(AssemblyFinishedReceiptDialog, {
    props: { scheduleProductId: planId, warehouseEntry: true, warehouseDirect: true }, global: settings,
  })
  wrappers.push(wrapper)
  await flushPromises()
  const place = async (index: number, location: string) => {
    const selects = wrapper.findAll('.receipt-placement')[index]!.findAllComponents(ElSelect)
    for (const [i, value] of ['warehouse', 'zone', location].entries()) {
      selects[i]!.vm.$emit('update:modelValue', value)
      await flushPromises()
    }
  }
  const click = async (label = '确认入库') => {
    await wrapper.findAll('button').find(button => button.text() === label)!.trigger('click')
    await flushPromises()
  }
  return { wrapper, place, click }
}
beforeEach(() => {
  vi.resetAllMocks()
  sessionStorage.clear()
  preview()
  api.post.mockImplementation((_path: string, payload: WarehouseReceiptBatch) => result({
    items: payload.lines.map((line, i) => ({
      schedule_product_id: line.schedule_product_id, id: 'id-' + i, receipt_number: 'RK-' + i, status: 'CONFIRMED',
    })),
  }))
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()) })

describe('仓库代装配入库', () => {
  it('原选择窗口按任务搜索仓库有权办理的成品', async () => {
    api.get.mockResolvedValue(result({ items: [], total: 0 }))
    const picker = mount(AssemblyPlanPicker, { props: { warehouseDirect: true, modelValue: false }, global: settings })
    wrappers.push(picker)
    await picker.setProps({ modelValue: true })
    await flushPromises()
    expect(api.get).toHaveBeenCalledExactlyOnceWith(base + 'warehouse-candidates/', expect.objectContaining({
      params: { q: '', page: 1, page_size: 20, page_by: 'task' },
    }))
  })

  it('未报工仍能填写订单范围内实收，选库位后单色也一次确认', async () => {
    const { wrapper, place, click } = await open()
    expect(api.get).toHaveBeenCalledWith(base + 'warehouse-preview/', expect.objectContaining({
      params: { schedule_product_id: planId, include_task: true },
    }))
    expect(wrapper.text()).not.toContain('请先完善报工依据')
    expect(wrapper.get('tbody tr').text()).toContain('SC-001')
    await wrapper.get('input[aria-label="本次入库数量"]').setValue('10')
    await click()
    expect(wrapper.text()).toContain('选择成品仓、库区和库位')
    expect(api.post).not.toHaveBeenCalled()
    await place(0, 'A1')
    await wrapper.get('input[aria-label="每箱数量"]').setValue('0')
    await click()
    expect(wrapper.text()).toContain('每箱数量必须为正整数')
    expect(api.post).not.toHaveBeenCalled()
    await wrapper.get('input[aria-label="每箱数量"]').setValue('5')
    await click()
    expect(api.post).toHaveBeenCalledExactlyOnceWith(base + 'warehouse-batch/', {
      request_id: expect.any(String), receipt_date: row.receipt_date, schedule_product_id: planId,
      lines: [{ schedule_product_id: planId, received_quantity: 10, location_id: 'A1', quantity_per_box: 5 }],
    }, expect.objectContaining({ headers: { 'If-Match': row.etag } }))
    expect(wrapper.emitted('submitted')).toHaveLength(1)
    expect(sessionStorage.length).toBe(0)
  })

  it('单色已有待确认时禁填，按生产任务单跳回原单', async () => {
    preview({ pending_receipt: true, received_total: 4, remaining_receivable: 6 })
    const { wrapper, click } = await open()
    expect(wrapper.get('input[aria-label="本次入库数量"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('确认原单')
    await click('入库记录')
    expect(api.push).toHaveBeenCalledWith({ name: 'finished-goods-inventory', query: { tab: 'pending', production_task_id: 'task-1' } })
    expect(api.post).not.toHaveBeenCalled()
  })

  it('多色逐行分配库位，断网后完整恢复并按原编号重试，不动装配提交', async () => {
    preview({ other_products: [{ ...row, schedule_product_id: secondId, actual_color: '白色' }] })
    sessionStorage.setItem('assembly-receipt:' + planId + ':user:7', '装配原值')
    const { wrapper, click, place } = await open()
    await wrapper.get('input[aria-label="蓝色本次入库数量"]').setValue('4')
    await wrapper.get('input[aria-label="白色本次入库数量"]').setValue('7')
    await place(0, 'A1')
    await place(1, 'A2')
    await wrapper.findAll('input[aria-label="每箱数量"]')[1]!.setValue('3')
    api.post.mockRejectedValueOnce(new AxiosError('网络中断'))
    await click()
    expect(api.post.mock.calls[0]?.[1].lines).toEqual([
      { schedule_product_id: planId, received_quantity: 4, location_id: 'A1', quantity_per_box: null },
      { schedule_product_id: secondId, received_quantity: 7, location_id: 'A2', quantity_per_box: 3 },
    ])
    preview({ etag: '"new"', other_products: [{ ...row, schedule_product_id: secondId, actual_color: '白色' }] })
    const restored = await open()
    expect(restored.wrapper.findAllComponents(ElSelect).map(s => s.props('modelValue'))).toEqual(['warehouse', 'zone', 'A1', 'warehouse', 'zone', 'A2'])
    await restored.click('核对本次提交')
    expect(api.post.mock.calls[1]).toEqual(api.post.mock.calls[0])
    expect(restored.wrapper.emitted('submitted')).toHaveLength(1)
    expect(sessionStorage.length).toBe(1)
    expect(sessionStorage.getItem('assembly-receipt:' + planId + ':user:7')).toBe('装配原值')
  })

  it('明确被拒时允许修正库位再提交', async () => {
    const { wrapper, click, place } = await open()
    await wrapper.get('input[aria-label="本次入库数量"]').setValue('4')
    await place(0, 'A1')
    api.post.mockRejectedValueOnce(Object.assign(new AxiosError(), {
      response: { status: 400, data: { error: { field_errors: { receipt: ['库位剩余 0 个箱位'] } } } },
    }))
    await click()
    expect(wrapper.text()).toContain('库位剩余 0 个箱位')
    expect(sessionStorage.length).toBe(0)
    await place(0, 'A2')
    await click()
    expect(api.post.mock.calls[1]?.[1].lines[0].location_id).toBe('A2')
    expect(wrapper.emitted('submitted')).toHaveLength(1)
  })
})
