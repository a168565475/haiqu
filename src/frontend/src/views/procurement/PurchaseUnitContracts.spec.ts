import { enableAutoUnmount, flushPromises, shallowMount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/purchaseOrders'
import type { PurchaseSheetPreview, SupplierPurchaseSheet, SupplierPurchaseSheetLine } from '@/types/purchaseOrder'
import SupplierPurchaseSheetEditorView from './SupplierPurchaseSheetEditorView.vue'
import PurchaseReturnConfirmDialog from '@/components/procurement/PurchaseReturnConfirmDialog.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }), useRoute: () => ({ params: { id: 'sheet-1' }, query: {} }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, moduleCan: () => true, hasPermission: () => true }) }))
vi.mock('@/api/purchaseOrders', async original => ({
  ...await original<typeof import('@/api/purchaseOrders')>(), fetchSupplierPurchaseSheet: vi.fn(),
  fetchSupplierPurchaseSheetPreview: vi.fn(), saveSupplierPurchaseSheetDisplay: vi.fn(), saveSupplierPurchaseSheet: vi.fn(),
}))
enableAutoUnmount(afterEach)
beforeEach(() => vi.resetAllMocks())

type SourceLine = Partial<SupplierPurchaseSheetLine> & Pick<SupplierPurchaseSheetLine, 'quantity' | 'unit' | 'unit_price' | 'amount'> & { set_line_number?: number }
type ContractCase = { name: string; lines: SourceLine[]; rows: string[][]; recordAmount: string; edits: Record<string, string> }
const pipe = { measurement_kind: 'PIPE', unit: '米' }
const setPricing = { anchor_id: 'anchor', quantity: 1400, unit_price: '5' }
const headers = ['产品名称', '产品规格', '物料属性', '颜色', '数量', '含税单价\n（元）', '金额\n（元）']

// 接口返回 Excel 的数量格式及金额原始精度；侧栏另显示两位小数的采购记录金额。
const contracts: ContractCase[] = [
  { name: '按米管材四位单价', lines: [{ ...pipe, part_name: '管材', quantity: '3', unit_price: '1.2345', amount: '3.7035', actual_bar_count: 1, raw_bar_length_m: '3', actual_purchase_meters: '3' }],
    rows: [['管材', '—', '1 根 × 3 米/根 = 3 米；单价：元/米', '—', '3 米', '1.2345', '3.7035']], recordAmount: '3.70',
    edits: { F6: '1.9876', G6: '5.96' } },
  { name: '管材按米采购保留原根数', lines: [{ ...pipe, part_name: '长料', actual_bar_count: 808, raw_bar_length_m: '3.35', actual_purchase_meters: '2706.8', quantity: '2706.8', unit_price: '2.5', amount: '6767' }],
    rows: [['长料', '—', '808 根 × 3.35 米/根 = 2706.8 米；单价：元/米', '—', '2706.8 米', '2.5', '6767']], recordAmount: '6767.00',
    edits: { E6: '2700 米', F6: '2.6' } },
  { name: '管材按重量采购', lines: [{ measurement_kind: 'PIPE_WEIGHT', part_name: '钢管', actual_bar_count: 808, raw_bar_length_m: '3.35', actual_purchase_meters: '2706.8', actual_purchase_weight_kg: '300', quantity: '300', unit: 'kg', unit_price: '2.5', amount: '750' }],
    rows: [['钢管', '—', '采购重量 300 kg；单价：元/kg', '—', '300 kg', '2.5', '750']], recordAmount: '750.00',
    edits: { C6: '包装实重另列', E6: '298 kg', F6: '2.8' } },
  { name: '五金按重量采购保留单重', lines: [{ measurement_kind: 'HARDWARE_WEIGHT', part_name: '铆钉', calculation_snapshot: { measurement_kind: 'HARDWARE_WEIGHT', hardware_quantity_unit: '个', hardware_unit_weight_kg: '0.00396' }, quantity: '0.04752', unit: 'KG', unit_price: '8.5', amount: '0.4039' }],
    rows: [['铆钉', '—', '—', '—', '0.04752 KG', '8.5', '0.4039']], recordAmount: '0.40', edits: { E6: '0.05 KG', F6: '9' } },
  { name: '塑料件规格、材质、要求和颜色分列', lines: [{ part_name: '半通', specification: '16', material: 'PE', remark: '无毛刺', quantity: '48.0000', unit: '只', unit_price: '0.4500', amount: '21.6000',
      material_attributes_snapshot: { fields: [{ key: 'plastic_color', label: '颜色', value: '黑色' }] } }],
    rows: [['半通', '16', '材质：PE；要求：无毛刺', '黑色', '48 只', '0.45', '21.6']], recordAmount: '21.60',
    edits: { C6: '材质：PP；要求：封样比对', D6: '深灰色' } },
  { name: '套餐主件计价、子件含价且各自保留实物数量', lines: [
      { source_purchase_order_line_id: 'anchor', part_name: '扣件', set_pricing: setPricing, set_line_number: 1, is_set_anchor: true, physical_quantity: '3200.0000', physical_unit: 'PCS', quantity: '1400', unit: '套', unit_price: '5', amount: '7000.0000' },
      { source_purchase_order_line_id: 'strap', part_name: '织带', set_pricing: setPricing, set_line_number: 1, is_set_anchor: false, physical_quantity: '1600.0000', physical_unit: '米', quantity: '1600.0000', unit: '米', unit_price: '', amount: '0.0000' },
    ], rows: [['扣件', '—', '套餐 1 · 实物 3200 PCS', '—', '1400 套', '5', '7000'], ['织带', '—', '套餐 1 · 已含套价', '—', '1600 米', '已含套价', '—']],
    recordAmount: '7000.00', edits: { E6: '1500 套', F6: '6', E7: '另附实物清单', F7: '随套提供', G7: '' } },
]

function preview(rows: string[][], display: Record<string, string> = {}): PurchaseSheetPreview {
  return {
    columns: [120, 120, 240, 72, 100, 100, 100], width: 852, height: (rows.length + 1) * 30,
    images: [], margins: { left: 8, right: 8, top: 8, bottom: 8 }, terms: {},
    rows: [headers, ...rows].map((row, index) => ({
      height: 30, cells: row.map((printed, column) => {
        const address = `${'ABCDEFG'[column]}${index + 5}`
        // 服务端把单位留在显示文本中，数字格的编辑值只带数字。
        const raw = column === 4 && index > 0 ? printed.split(' ')[0]! : printed
        return { address, colspan: 1, rowspan: 1, editable: true, editValue: display[address] ?? raw,
          runs: [{ text: display[address] ?? printed, style: {} }], style: {} }
      }),
    })),
  }
}

async function render(contract: ContractCase, status: 'DRAFT' | 'PUBLISHED') {
  const lines: SupplierPurchaseSheetLine[] = contract.lines.map(line => ({
    source_purchase_order_line_id: 'line-1', part_name: '', product_name: '', product_specification: '',
    specification: '', material: '', delivery_date: '', remark: '', ...line,
  }))
  const party = { name: '测试单位', address: '', phone: '', contact: '' }
  const sheet: SupplierPurchaseSheet = {
    id: 'sheet-1', sheet_number: 'CG-1', version_number: 1, status, status_display: status, template_code: 'GENERIC',
    template_name: '通用合同', supplier_name_snapshot: '乙方', line_images: [], total_amount: lines[0]!.amount,
    series_id: 'series-1', purchase_order_id: 'order-1', purchase_order_number: 'PO-1', purchase_request_id: null,
    purchase_request_number: null, production_task_number: null, sales_order_number: '', is_historical_unlinked: false,
    supplier_id: 'supplier-1', supplier_number_snapshot: '', supplier_phone_snapshot: '', procurement_batch_number: '',
    is_current: true, template_version_id: 'v1', template_id: 'generic', template_version_number: 1, template_version_name: '',
    seal_image: null, pdf_ready: false, published_at: null, updated_by_name: '', created_at: '', updated_at: '',
    content_snapshot: { sheet_number: 'CG-1', purchase_date: '', tax_rate: '', freight_bearer: '', remark: '',
      payment_and_delivery: '', delivery_handover: '', special_instructions: '', dispute_resolution: '', effectiveness: '',
      show_image: false, seal_status: 'NOT_UPLOADED', title: '通用采购合同', order: { sales_order_number: '', production_task_number: '' }, buyer: party, seller: party, quality_standards: ['验收合格'],
      settlement_mode: 'NORMAL', total_amount: lines[0]!.amount, lines },
  }
  vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data: sheet, etag: 'v1' })
  vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(preview(contract.rows))
  const wrapper = shallowMount(SupplierPurchaseSheetEditorView, {
    global: { plugins: [ElementPlus, createPinia()], renderStubDefaultSlot: true, stubs: { PurchaseSheetOriginalPreview: false, ElButton: false } },
  })
  await flushPromises()
  return { wrapper, sheet }
}

describe.each(contracts)('$name', contract => {
  it.each(['DRAFT', 'PUBLISHED'] as const)('%s 显示原合同的采购单位和金额', async status => {
    const { wrapper } = await render(contract, status)
    const rows = wrapper.get('table[aria-label="供应商采购表"]').findAll('tbody tr')
    expect(rows.map(row => row.findAll('td').map(cell => cell.text()))).toEqual([headers, ...contract.rows])
    expect(wrapper.get('aside .published-amount').text()).toContain(`¥${contract.recordAmount}`)
    expect(wrapper.get('aside').text()).toContain('导出 Excel')
    expect(wrapper.find('td textarea').exists()).toBe(status === 'DRAFT')
  })

  it('草稿保存只提交手填格，保留来源行、计价依据及采购金额', async () => {
    const { wrapper, sheet } = await render(contract, 'DRAFT')
    const original = structuredClone(sheet.content_snapshot)
    for (const [address, value] of Object.entries(contract.edits)) {
      await wrapper.get(`[aria-label="编辑 ${address}"]`).setValue(value)
    }
    vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockResolvedValue({
      data: { ...sheet, content_snapshot: { ...original, display_cells: contract.edits } }, etag: 'v2',
    })
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(preview(contract.rows, contract.edits))
    await wrapper.get('aside [data-testid="sheet-display-save"]').trigger('click')
    await flushPromises()
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', contract.edits, 'v1')
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled()
    expect(sheet.content_snapshot).toEqual(original)
    expect(wrapper.get('aside .published-amount').text()).toContain(`¥${contract.recordAmount}`)
    for (const [address, value] of Object.entries(contract.edits)) {
      expect(wrapper.get<HTMLTextAreaElement>(`[aria-label="编辑 ${address}"]`).element.value).toBe(value)
    }
  })
})

describe('管材退货', () => {
  it('退货数量与单位列均使用采购单位米，不再显示根数换算提示', () => {
    const wrapper = shallowMount(PurchaseReturnConfirmDialog, { props: { visible: true, submitting: false, action: 'view', record: {
      id: 'return-1', status: 'COMPLETED', lines: [{ id: 'pipe', quantity: '33.5000', unit: '米', raw_bar_length_m: '3.35', return_bar_count: 10 }],
    } as never }, global: { plugins: [ElementPlus], stubs: { ElDialog: { template: '<div><slot /></div>' } } } })
    const cells = wrapper.get('tbody tr').findAll('td')
    expect(cells[3]!.text()).toBe('33.5'); expect(cells[4]!.text()).toBe('米')
    expect(cells[3]!.attributes('title')).toBeUndefined()
    wrapper.unmount()
  })
})
