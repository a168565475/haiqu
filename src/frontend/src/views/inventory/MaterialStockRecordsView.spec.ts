import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { afterEach, expect, it, vi } from 'vitest'
import { fetchMaterialStockRecords } from '@/api/materialStockRecords'
import type { MaterialStockRecord } from '@/types/materialStockRecords'
import type { OutboundLine } from '@/types/outboundDocument'
import MaterialStockRecordsView from './MaterialStockRecordsView.vue'

vi.mock('@/api/materialStockRecords', () => ({ fetchMaterialStockRecords: vi.fn() }))
vi.mock('@/directives/glassSpotlight', () => ({ vGlassSpotlight: {} }))
const base: MaterialStockRecord = {
  id: 'r1', origin_id: 'd1', source_type: 'MATERIAL_ISSUE', task_number: 'HT-005', voucher_number: 'LL005',
  item_name: '铆钉', specification: '3.0', color: '银色', actual_quantity: '12.0000', stock_unit: '个',
  business_date: '2026-12-15', actor_name: '经手人', recipient_name: '领用员工', warehouse_name: '五金仓',
  zone_name: '一楼', note: '', movement_label: '车间实发', origin_section_display: '', counterparty: '',
}
const line: OutboundLine = {
  item_name: '铆钉', specification: '3.0', color: '银色', quantity: '12.0000', unit: '个', warehouse: '五金仓', zone: '一楼',
  movements: ['LL006', 'LL007'].map((number, i) => ({
    number, product: '椅子', product_color: i ? '深灰' : '藏青', quantity: '6', actor: '仓库员',
  })),
}

function render(row: MaterialStockRecord, direction: 'IN' | 'OUT') {
  vi.mocked(fetchMaterialStockRecords).mockResolvedValue({ data: [row], total: 1, show_other: false })
  return mount(MaterialStockRecordsView, { props: { direction }, global: {
    plugins: [ElementPlus],
    stubs: {
      ElDatePicker: true, PurchaseInboundHistory: true,
      AppWindowDialog: { props: ['modelValue'], template: '<div v-if="modelValue" role="dialog"><slot/></div>' },
    },
  } })
}

afterEach(() => vi.clearAllMocks())

it('按子单和材料分类查询，选择后展示整单明细，保留每行的原单', async () => {
  const wrapper = render({ ...base, outbound: { number: 'LL005', workshop: '装配车间',
    lines: [line, { ...line, item_name: '铁垫片', zone: '二楼' }] } }, 'OUT')
  try {
    await flushPromises()
    await wrapper.get('input[aria-label="品名、规格或原单号"]').setValue('LL007')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    await wrapper.get('button:nth-child(3)[aria-pressed]').trigger('click')
    await flushPromises()
    expect(fetchMaterialStockRecords).toHaveBeenLastCalledWith(
      expect.objectContaining({ direction: 'OUT', section: 'HARDWARE', q: 'LL007', page: 1 }), expect.anything())
    const rows = wrapper.findAll('tbody tr.el-table__row')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('LL005')
    expect(rows[0].text()).toContain('装配车间')
    expect(rows[0].get('.product-list-summary__label').text()).toBe('铆钉')
    expect(rows[0].get('.product-list-summary__count').text()).toBe('+1')
    await rows[0].get('.action-select-button').trigger('click')
    await flushPromises()
    const dialog = wrapper.get('[role="dialog"]')
    expect(dialog.findAll('tbody tr.el-table__row')).toHaveLength(2)
    expect(dialog.text()).toContain('铁垫片')
    expect(dialog.text()).toContain('二楼')
    expect(dialog.get('.product-list-summary__label').text()).toBe('LL006')
    expect(dialog.get('.product-list-summary__count').text()).toBe('+1')
    expect(dialog.text()).toContain('12 个')
  } finally { wrapper.unmount() }
})

it('入库保留原单明细和实收数量列', async () => {
  const wrapper = render({ ...base, movement_label: '普通收料', voucher_number: 'RK005' }, 'IN')
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('实收数量')
    await wrapper.get('tbody .el-button').trigger('click')
    expect(wrapper.get('[role="dialog"]').text()).toContain('RK005')
    expect(wrapper.find('.outbound-lines').exists()).toBe(false)
  } finally { wrapper.unmount() }
})
