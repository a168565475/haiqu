import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'
import Detail from './detail.vue'
import { printingPickupKey } from '@/utils/printingPickup'

const { fetchDetail } = vi.hoisted(() => ({ fetchDetail: vi.fn() }))
vi.mock('@/api/outsourcingMobile', () => ({ fetchMobileOutsourcingDetail: fetchDetail }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: {id: 41}, hasPermission: () => true }) }))

const stubs = {
  WorkPage: { template: '<main><slot /><slot name="footer" /></main>' },
  PrintingPickupDrawer: true,
}

async function chooseColor(label: string) {
  const trigger = document.querySelector<HTMLButtonElement>('[role="combobox"][aria-label="产品颜色"]')!
  trigger.click()
  await flushPromises()
  const option = [...document.querySelectorAll<HTMLElement>('[role="option"]')].find(row => row.textContent?.includes(label))
  expect(option).toBeDefined()
  option!.click()
  await flushPromises()
}

it('按选中的产品颜色读取仓库明细，整单辅料独立展示', async () => {
  const members = [
    { id: 'blue', product_name: '空心椅', product_color_display: '藏青（534C）' },
    { id: 'green', product_name: '空心椅', product_color_display: '暗军绿（5753C）' },
  ]
  fetchDetail.mockImplementation(async ({ id }) => ({
    id, is_plan: true, sewing_products: members,
    plan_summary: { quantity_totals: id === 'blue' ? [{ unit: '套', received_quantity: '40' }] : [
      { unit: '套', received_quantity: '3' }, { unit: '个', received_quantity: '2' },
    ] },
    receipt_records: id === 'blue' ? [
      { id: 'first', receipt_date: '2026-12-02', receipt_number: 'RC-1', lines: [{ received_quantity: '16', unit: '套' }] },
      { id: 'second', receipt_date: '2026-12-04', receipt_number: 'RC-2', lines: [
        { received_quantity: '10', unit: '套' }, { received_quantity: '14', unit: '套' },
      ] },
    ] : [{ id: 'green-receipt', receipt_date: '2026-12-03', receipt_number: 'RC-3',
      lines: [{ received_quantity: '3', unit: '套' }, { received_quantity: '2', unit: '个' }] }],
    inputs: [{ component_identity: 'fabric', part_name: '面布', target_quantity: '10', dispatched_quantity: '2', unit: '片' }],
    lines: [{ id, part_name: id === 'blue' ? '藏青椅面' : '暗军绿椅面', quantity: '5', dispatched_quantity: '0', received_quantity: '1', receivable_quantity: '0' }],
    group_records: [{ id: 'group', materials: [{ id: 'buckles', name: '黑扣', quantity: '7', unit: '个' }] }],
  }))
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/outsourcing/detail', component: Detail }] })
  await router.push('/outsourcing/detail?id=blue&craft=SEWING&warehouse=1')
  const wrapper = mount(Detail, { attachTo: document.body, global: { plugins: [router], stubs } })
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('藏青椅面')
    expect(wrapper.get('.receipt-total').text()).toContain('40 套')
    expect(wrapper.findAll('.receipt-timeline summary').map(row => row.text())).toEqual([
      expect.stringContaining('实收 24 套'), expect.stringContaining('实收 16 套'),
    ])
    expect(wrapper.get('[role="combobox"][aria-label="产品颜色"]').text()).toContain('藏青（534C）')
    await chooseColor('暗军绿（5753C）')
    expect(fetchDetail).toHaveBeenLastCalledWith(expect.objectContaining({ id: 'green', warehouse: true }))
    expect(wrapper.text()).toContain('暗军绿椅面')
    expect(wrapper.get('.receipt-total').text()).toContain('3 套、2 个')
    expect(wrapper.get('.receipt-timeline summary').text()).toContain('实收 3 套、2 个')
    expect(wrapper.find('.shared-materials').element.hasAttribute('open')).toBe(false)
    expect(wrapper.get('.line-progress-row').text()).not.toContain('已发')
    expect(wrapper.text()).toContain('已发 2 片')
    expect(wrapper.text()).not.toContain('藏青椅面')
    expect(wrapper.findAll('.shared-materials .rec-line')).toHaveLength(1)
    expect(wrapper.get('.shared-materials').text()).toContain('黑扣')
  } finally {
    wrapper.unmount()
  }
})

it('历史混色批次在整单只出现一次，选产品后按分配行核对局部合计', async () => {
  const records = [
    {id: 'mixed', receipt_date: '2026-12-04', receipt_number: 'RH-2',
      lines: [{order_line_id: 'a1', received_quantity: '2.25', unit: '米'}, {order_line_id: 'b1', received_quantity: '3.5', unit: '米'}]},
    {id: 'b-only', receipt_date: '2026-12-01', receipt_number: 'RH-1', lines: [{order_line_id: 'b1', received_quantity: '1', unit: '米'}]},
  ]
  fetchDetail.mockClear().mockResolvedValue({id: 'old', lines: [
    {id: 'a1', legacy_product_id: 'a', factory_name: '甲厂', received_quantity: '2.25', unit: '米'},
    {id: 'b1', legacy_product_id: 'b', factory_name: '乙厂', received_quantity: '4.5', unit: '米'},
  ], legacy_products: [{id: 'a', label: '空心椅 · 藏青（534C）'}, {id: 'b', label: '空心椅 · 藏青（289C）'}],
    receipt_records: records})
  const router = createRouter({history: createMemoryHistory(), routes: [{path: '/outsourcing/detail', component: Detail}]})
  await router.push('/outsourcing/detail?id=old&access=REGULAR&craft=SEWING&focus=receipts')
  const wrapper = mount(Detail, {attachTo: document.body, global: {plugins: [router], stubs}})
  try {
    await flushPromises()
    expect(wrapper.get('.receipt-total').text()).toContain('6.75 米')
    expect(wrapper.findAll('.receipt-timeline summary')).toHaveLength(2)
    await chooseColor('藏青（534C）')
    expect(wrapper.get('.receipt-total').text()).toContain('2.25 米')
    expect(wrapper.findAll('.receipt-timeline summary')).toHaveLength(1)
    expect(wrapper.get('.receipt-timeline summary').text()).toContain('实收 2.25 米')
    expect(wrapper.text()).not.toContain('乙厂')
    await chooseColor('藏青（289C）')
    expect(wrapper.get('.receipt-total').text()).toContain('4.5 米')
    expect(wrapper.findAll('.receipt-timeline summary')).toHaveLength(2)
    await chooseColor('整单')
    expect(wrapper.get('.receipt-timeline summary').text()).toContain('实收 5.75 米')
    expect(fetchDetail).toHaveBeenCalledTimes(1)
  } finally {
    wrapper.unmount()
  }
})

it.each([
  { canDispatch: false, remainder: '4', visible: false },
  { canDispatch: true, remainder: '0', visible: false },
  { canDispatch: true, remainder: '4', visible: true },
  { canDispatch: true, remainder: '2', status: 'COMPLETED', visible: true },
  { canDispatch: true, remainder: '0', pending: true, visible: true },
  { canDispatch: false, remainder: '0', pending: true, visible: false },
])('单据交接权 $canDispatch，剩余 $remainder 片，上次登记待核对 $pending', async ({ canDispatch, remainder, pending, status, visible }) => {
  const key = printingPickupKey(41, 'print')
  if (pending) sessionStorage.setItem(key, 'saved')
  fetchDetail.mockResolvedValue({
    id: 'print', status: status ?? 'PROCESSING', is_plan: true, screen_print_pieces: true,
    permissions: { can_dispatch: canDispatch }, lines: [{ id: 'line', receivable_quantity: remainder }],
  })
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/outsourcing/detail', component: Detail }] })
  await router.push('/outsourcing/detail?id=print&craft=SCREEN_PRINTING&pickup=1')
  const wrapper = mount(Detail, { global: { plugins: [router], stubs } })
  try {
    await flushPromises()
    expect(wrapper.find('printing-pickup-drawer-stub').exists()).toBe(visible)
    expect(wrapper.text().includes(pending ? '核对上次拉货' : '登记拉货')).toBe(visible)
  } finally {
    wrapper.unmount()
    sessionStorage.removeItem(key)
  }
})
