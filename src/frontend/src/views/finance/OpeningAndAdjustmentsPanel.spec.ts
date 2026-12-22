import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { beforeEach, expect, it, vi } from 'vitest'
import { listOpeningPayables, listPayableAdjustments, voidOpeningPayable, voidPayableAdjustment } from '@/api/financeOpeningAdjustments'
import { createSupplierInvoice, listSupplierInvoices, voidSupplierInvoice } from '@/api/financeSupplierInvoices'
import { manualOptions } from '@/api/financeManualPayables'
import OpeningAndAdjustmentsPanel from './OpeningAndAdjustmentsPanel.vue'
import SupplierInvoiceDialog from './SupplierInvoiceDialog.vue'
import { payableRoute } from './supplierLedgerDisplay'

const state = vi.hoisted(() => ({ permissions: [] as string[] }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({
  user: null, hasPermission: (permission: string) => state.permissions.includes(permission),
}) }))
vi.mock('@/api/financeOpeningAdjustments', () => ({
  listOpeningPayables: vi.fn(), listPayableAdjustments: vi.fn(), voidOpeningPayable: vi.fn(), voidPayableAdjustment: vi.fn(),
}))
vi.mock('@/api/financeSupplierInvoices', () => ({
  createSupplierInvoice: vi.fn(), listSupplierInvoices: vi.fn(), voidSupplierInvoice: vi.fn(),
}))
vi.mock('@/api/financeManualPayables', () => ({ manualOptions: vi.fn() }))

const meta = { total: 1, page: 1, page_size: 20 }
const row = { id: 'row-1', number: 'QCYF1', party_name: '测试单位', amount: '1000.00', paid_amount: '0.00',
  remaining_amount: '1000.00', payment_status: 'WAITING_PAYMENT', status: 'ACTIVE', status_display: '有效', etag: '"v1"' }

beforeEach(() => {
  vi.clearAllMocks()
  state.permissions = ['finance.confirm_purchasepayable']
  vi.mocked(listOpeningPayables).mockResolvedValue({ data: [row], meta } as never)
  vi.mocked(listPayableAdjustments).mockResolvedValue({ data: [{ ...row, number: 'YFTZ1' }], meta } as never)
  vi.mocked(listSupplierInvoices).mockResolvedValue({ data: [{ ...row, number: 'GYFP1', amount: '88.00' }], meta } as never)
  vi.mocked(manualOptions).mockResolvedValue({ suppliers: [{ id: 'supplier-1', name: '甲材料' }], factories: [] } as never)
  vi.spyOn(ElMessageBox, 'prompt').mockResolvedValue({ value: ' 录错 ', action: 'confirm' } as never)
})

const button = (wrapper: ReturnType<typeof mount>, text: string) => wrapper.findAll('button').find(item => item.text() === text)

it('重新打开时沿用搜索条件，期初与调账可凭版本作废', async () => {
  const wrapper = mount(OpeningAndAdjustmentsPanel, {
    props: { partyType: 'SUPPLIER', externalQuery: '测试', externalSubTab: 'opening' }, global: { plugins: [ElementPlus] },
  })
  await flushPromises()
  expect(listOpeningPayables).toHaveBeenCalledWith({ page: 1, q: '测试', party_type: 'SUPPLIER' }, expect.any(AbortSignal))
  await button(wrapper, '作废')!.trigger('click'); await flushPromises()
  expect(voidOpeningPayable).toHaveBeenCalledWith('row-1', '录错', '"v1"')
  await wrapper.setProps({ externalSubTab: 'adjustment' }); await flushPromises()
  await button(wrapper, '作废')!.trigger('click'); await flushPromises()
  expect(voidPayableAdjustment).toHaveBeenCalledWith('row-1', '录错', '"v1"')
  wrapper.unmount()
})

it('搜索无结果与本来没有记录分开提示', async () => {
  const empty = { data: [], meta: { ...meta, total: 0 } } as never
  vi.mocked(listOpeningPayables).mockResolvedValue(empty)
  vi.mocked(listPayableAdjustments).mockResolvedValue(empty)
  const wrapper = mount(OpeningAndAdjustmentsPanel, {
    props: { partyType: 'SUPPLIER', externalQuery: '查不到', externalSubTab: 'opening' }, global: { plugins: [ElementPlus] },
  })
  await flushPromises()
  expect(wrapper.text()).toContain('没有匹配的期初记录')
  await button(wrapper, '清除筛选')!.trigger('click')
  expect(wrapper.emitted('clearSearch')).toHaveLength(1)
  await wrapper.setProps({ externalQuery: '', externalSubTab: 'adjustment' }); await flushPromises()
  expect(wrapper.text()).toContain('暂无调账 / 扣款记录')
  wrapper.unmount()
})

it('没有确认权限时不显示作废', async () => {
  state.permissions = []
  const wrapper = mount(OpeningAndAdjustmentsPanel, { props: { partyType: 'FACTORY' }, global: { plugins: [ElementPlus] } })
  await flushPromises()
  expect(button(wrapper, '作废')).toBeUndefined()
  wrapper.unmount()
})

it('收票登记选定单位后列出已登记发票，可作废', async () => {
  const wrapper = mount(SupplierInvoiceDialog, { props: { visible: true }, global: { plugins: [ElementPlus],
    stubs: { AppWindowDialog: { template: '<div><slot /><slot name="footer" /></div>' } } } })
  await flushPromises()
  expect(listSupplierInvoices).not.toHaveBeenCalled()
  wrapper.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'supplier-1'); await flushPromises()
  expect(listSupplierInvoices).toHaveBeenCalledWith({ page: 1, supplier_id: 'supplier-1' }, expect.any(AbortSignal))
  expect(wrapper.text()).toContain('88.00')
  await button(wrapper, '作废')!.trigger('click'); await flushPromises()
  expect(voidSupplierInvoice).toHaveBeenCalledWith('row-1', '录错', '"v1"')
  expect(listSupplierInvoices).toHaveBeenCalledTimes(2)
  expect(createSupplierInvoice).not.toHaveBeenCalled()
  wrapper.unmount()
})

it('加工厂的期初单从外发应付打开', () => {
  expect(payableRoute('OPENING', 'x', true).name).toBe('finance-outsource-payables')
  expect(payableRoute('OPENING', 'x').name).toBe('finance-purchase-payables')
})
