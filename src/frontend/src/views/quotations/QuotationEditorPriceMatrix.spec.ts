import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessage } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchCustomerEntity, fetchEntityAddresses } from '@/api/customers'
import { fetchAllProductionDataRecords } from '@/api/productionData'
import * as api from '@/api/quotations'
import { fetchAllMasterDataRecords } from '@/api/referenceData'
import QuotationEditorView from './QuotationEditorView.vue'

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { quotationId: 'quotation-1' }, query: { section: 'price-basis' } }),
  useRouter: () => ({ push: vi.fn() }),
  onBeforeRouteLeave: vi.fn(),
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true, canFor: () => true, user: null }) }))
vi.mock('@/api/quotations', async original => ({
  ...await original<typeof import('@/api/quotations')>(),
  fetchQuotation: vi.fn(), fetchQuotationVersion: vi.fn(), saveQuotationPriceMatrix: vi.fn(),
}))
vi.mock('@/api/customers', async original => ({
  ...await original<typeof import('@/api/customers')>(),
  fetchCustomerEntity: vi.fn(), fetchEntityAddresses: vi.fn(),
}))
vi.mock('@/api/referenceData', () => ({ fetchAllMasterDataRecords: vi.fn() }))
vi.mock('@/api/productionData', () => ({ fetchAllProductionDataRecords: vi.fn() }))

const basis = { id: 'basis-1', label: 'FOB 宁波', incoterm_code: 'FOB', named_place: '宁波', currency_code: 'CNY', is_default: true, notes: '' }
function line(id: string, unitPrice: string | null, basisPrice?: string) {
  return {
    id, line_number: 1, product_description_snapshot: `产品 ${id}`, specification_snapshot: '规格', quantity: '500.0000', unit_code: 'PCS',
    unit_price: unitPrice, line_total: null, packaging: null, product_image: null, source_inquiry_item: null,
    basis_prices: basisPrice === undefined ? [] : [{ price_basis_id: 'basis-1', unit_price: basisPrice }],
  }
}

let wrapper: ReturnType<typeof mount> | undefined
afterEach(() => { wrapper?.unmount(); wrapper = undefined })

async function openEditor(lines: ReturnType<typeof line>[], priceBases: typeof basis[]) {
  const version = {
    id: 'version-1', version_number: 1, status: 'DRAFT', status_display: '草稿', currency_code: 'CNY', valid_until: null, notes: '', created_at: '2026-12-22T00:00:00Z',
    subtotal_amount: '0', total_amount: '0', terms_snapshot: {}, template_snapshot: {}, template_config: {}, transaction_entity_snapshot: {}, lines, price_bases: priceBases,
  }
  const quotation = { id: 'quotation-1', quotation_number: 'QUO-TEST', subject: '测试报价', customer_name: '测试客户', allowed_actions: { edit: true }, current_version: { id: 'version-1' } }
  vi.mocked(api.fetchQuotation).mockResolvedValue({ data: quotation, etag: '"1"' } as never)
  vi.mocked(api.fetchQuotationVersion).mockResolvedValue({ data: version, etag: '"1"' } as never)
  vi.mocked(api.saveQuotationPriceMatrix).mockResolvedValue({ data: version, etag: '"2"' } as never)
  wrapper = mount(QuotationEditorView, {
    global: {
      plugins: [ElementPlus],
      stubs: {
        AppWindowDialog: { props: ['modelValue'], template: '<div v-if="modelValue" class="window"><slot /><slot name="footer" /></div>' },
        InquiryProductDialog: true, BuyerMasterDataDialog: true, SellerProfileDialog: true, SellerSubjectCard: true,
      },
    },
  })
  await flushPromises()
  await flushPromises()
  const window = wrapper.get('.window')
  return {
    window,
    prices: () => window.findAll('.price-matrix-table .el-table__body input'),
    save: async () => { await window.findAll('button').find(button => button.text() === '保存价格方案')!.trigger('click'); await flushPromises() },
  }
}

describe('报价页价格方案', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(fetchCustomerEntity).mockRejectedValue(new Error('测试不加载买方'))
    vi.mocked(fetchEntityAddresses).mockRejectedValue(new Error('测试不加载买方'))
    vi.mocked(fetchAllMasterDataRecords).mockResolvedValue([])
    vi.mocked(fetchAllProductionDataRecords).mockResolvedValue([])
  })

  it('没有单价的产品保持空白，未填时不能保存', async () => {
    const warning = vi.spyOn(ElMessage, 'warning').mockReturnValue(undefined as never)
    const { window, prices, save } = await openEditor([line('a', null), line('b', '20.0000')], [])
    expect(prices().map(input => (input.element as HTMLInputElement).value)).toEqual(['', '20.0000'])

    await window.get('input[placeholder="如：FOB 宁波"]').setValue('FOB 宁波')
    await window.get('input[placeholder="请输入地点或港口"]').setValue('宁波')
    window.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'FOB')
    for (const value of ['', '  ']) {
      await prices()[0]!.setValue(value)
      await save()
    }
    expect(warning.mock.calls).toEqual([['请为每个价格口径的全部产品填写有效单价。'], ['请为每个价格口径的全部产品填写有效单价。']])
    expect(api.saveQuotationPriceMatrix).not.toHaveBeenCalled()

    await prices()[0]!.setValue('9.5')
    await save()
    const payload = vi.mocked(api.saveQuotationPriceMatrix).mock.calls[0]![1]
    expect(payload[0]!.line_prices).toEqual([{ quotation_line_id: 'a', unit_price: '9.5' }, { quotation_line_id: 'b', unit_price: '20.0000' }])
  })

  it('已有方案里缺价的产品保持空白，明确填写的 0 保留', async () => {
    const { prices } = await openEditor([line('a', '0.0000', '0.0000'), line('b', null)], [basis])
    expect(prices().map(input => (input.element as HTMLInputElement).value)).toEqual(['0.0000', ''])
  })

  it('数量去掉多余的小数零，不再被截断', async () => {
    const { window } = await openEditor([line('a', '9.0000'), { ...line('b', '9.0000'), quantity: '1200.5000' }], [])
    const cells = (table: typeof window, index: number) => table.findAll('.el-table__body tr').map(row => row.findAll('td')[index]!.text())
    expect(cells(wrapper!.get('.product-card .el-table'), 2)).toEqual(['500', '1,200.5'])
    expect(cells(window.get('.price-matrix-table'), 1)).toEqual(['500', '1,200.5'])
  })
})
