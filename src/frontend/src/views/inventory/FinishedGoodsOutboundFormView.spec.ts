import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import FinishedGoodsOutboundFormView from './FinishedGoodsOutboundFormView.vue'

const api = vi.hoisted(() => ({ batches: vi.fn(), options: vi.fn(), create: vi.fn(), push: vi.fn() }))
const scope = vi.hoisted(() => ({ production_task_id: 'task1', warehouse_id: 'w', zone_id: 'z' }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: scope }), useRouter: () => ({ push: api.push }) }))
vi.mock('@/api/inventory', () => ({ fetchOutboundBatches: api.batches, fetchInventoryOptions: api.options,
  createFinishedGoodsOutbound: api.create }))
let wrapper: ReturnType<typeof mount>
beforeEach(async () => {
  vi.resetAllMocks()
  api.batches.mockResolvedValue(['藏青', '藏青', '深灰'].map((actual_color, i) => ({
    id: 'r' + i, receipt_number: 'CPRK-' + i, task_number_snapshot: 'HT26226',
    product_name_snapshot: '扶手椅', actual_color, location_number: 'A1-' + i, unit_name: '张',
    remaining_quantity: [1500, 300, 3200][i], quantity_per_box: 4,
  })))
  api.options.mockResolvedValue({ employees: [{ id: 'worker', display_name: '仓管' }] })
  api.create.mockResolvedValue({ id: 'new' })
  wrapper = mount(FinishedGoodsOutboundFormView, { attachTo: document.body, global: { plugins: [ElementPlus] } })
  await flushPromises()
})
afterEach(() => wrapper.unmount())

it('整单带出各库位，首格聚焦，回车和下键同列向下，超量拦截，留空的库位不提交', async () => {
  expect(api.batches).toHaveBeenCalledExactlyOnceWith(scope)
  const inputs = wrapper.findAll('input[placeholder="填写数量"]')
  const submit = wrapper.get('footer .el-button--primary')
  expect(inputs).toHaveLength(3)
  expect(document.activeElement).toBe(inputs[0]!.element)
  expect(submit.attributes('disabled')).toBeDefined()
  await inputs[0]!.setValue('500')
  await inputs[0]!.trigger('keydown', { key: 'Enter' })
  expect(document.activeElement).toBe(inputs[1]!.element)
  await inputs[1]!.trigger('keydown', { key: 'ArrowDown' })
  expect(document.activeElement).toBe(inputs[2]!.element)
  await inputs[2]!.setValue('3201')
  expect(submit.attributes('disabled')).toBeDefined()
  expect(wrapper.findAll('.outbound-quantity input[aria-invalid="true"]')).toHaveLength(1)
  expect(inputs[2]!.attributes('aria-description')).toBe('最多可出库 3,200 张')
  await submit.trigger('click')
  expect(api.create).not.toHaveBeenCalled()
  await inputs[2]!.setValue('800')
  wrapper.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'worker')
  await flushPromises()
  await submit.trigger('click')
  await flushPromises()
  expect(api.create).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    responsible_employee_id: 'worker', loading_fee: 0, other_fee: 0,
    items: [
      { receipt_id: 'r0', expected_remaining_quantity: 1500, outbound_quantity: 500, quantity_per_box: 4 },
      { receipt_id: 'r2', expected_remaining_quantity: 3200, outbound_quantity: 800, quantity_per_box: 4 },
    ],
  }), [])
  expect(api.push).toHaveBeenCalledExactlyOnceWith({ name: 'finished-goods-outbound-detail', params: { outboundId: 'new' } })
})

it('每箱数量只校验本次出库的行，错误可清零修正', async () => {
  const boxes = wrapper.findAll('input[aria-label$="每箱数量"]')
  const quantities = wrapper.findAll('input[placeholder="填写数量"]')
  const submit = wrapper.get('footer .el-button--primary')
  await boxes[0]!.setValue('0')
  await quantities[1]!.setValue('2')
  expect(submit.attributes('disabled')).toBeUndefined()
  await quantities[0]!.setValue('1')
  expect(submit.attributes('disabled')).toBeDefined()
  await wrapper.get('tbody tr:first-child button').trigger('click')
  expect(submit.attributes('disabled')).toBeUndefined()
  expect(wrapper.findAll('tbody tr')).toHaveLength(3)
})
