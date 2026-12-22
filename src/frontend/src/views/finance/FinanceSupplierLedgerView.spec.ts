import { flushPromises, mount } from '@vue/test-utils'
import { AxiosError, type AxiosResponse } from 'axios'
import ElementPlus, { ElOption, ElSelect } from 'element-plus'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, expect, it, vi } from 'vitest'
import { fetchSupplierLedger, fetchSupplierLedgerEntries, fetchSupplierLedgerOptions, fetchSupplierPaymentOptions } from '@/api/financeSupplierLedger'
import { apiClient } from '@/api/request'
import SupplierPaymentApplicationForm from './SupplierPaymentApplicationForm.vue'
import FinanceSupplierLedgerView from './FinanceSupplierLedgerView.vue'
import SupplierSettlementForm from './SupplierSettlementForm.vue'
import type { SupplierLedgerOption } from '@/types/financeSupplierLedger'

vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({
  identityReady: true, identityGeneration: 0, user: null,
  hasPermission: (permission: string) => ['finance.view_supplierledger', 'finance.add_supplierpayment'].includes(permission),
}) }))
vi.mock('@/api/financeSupplierLedger', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/financeSupplierLedger')>(),
  fetchSupplierLedger: vi.fn(), fetchSupplierLedgerEntries: vi.fn(), fetchSupplierLedgerOptions: vi.fn(), fetchSupplierPaymentOptions: vi.fn(),
}))

afterEach(() => vi.unstubAllGlobals())

async function setupLedger(narrow: boolean, supplierId?: string, factory?: SupplierLedgerOption) {
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: narrow, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  const suppliers = [
    { id: 'supplier-1', supplier_name: '华东管材', supplier_number: 'GYS01' },
    { id: 'supplier-2', supplier_name: '华南五金', supplier_number: 'GYS02' },
  ]
  vi.mocked(fetchSupplierLedgerOptions).mockResolvedValue(factory ? [...suppliers, factory] : suppliers)
  vi.mocked(fetchSupplierPaymentOptions).mockResolvedValue({
    suppliers: factory?.can_settle ? [...suppliers, factory] : suppliers, accounts: [],
  })
  vi.mocked(fetchSupplierLedger).mockResolvedValue({ data: [], meta: { page: 1, page_size: 50, total: 0, total_pages: 1 } })
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { name: 'finance-supplier-ledger', path: '/', component: FinanceSupplierLedgerView },
    { name: 'finance-purchase-payables', path: '/payables', component: { template: '<div />' } },
  ] })
  await router.push({ name: 'finance-supplier-ledger', query: { month: '2026-12', supplier_id: supplierId } })
  return mount(FinanceSupplierLedgerView, { attachTo: document.body, global: { plugins: [router, ElementPlus],
    stubs: { AppWindowDialog: { template: '<div><slot /><slot name="footer" /></div>' } },
  } })
}

it.each([false, true])('供应商下拉直接列出有往来记录的选项（窄屏 %s）', async narrow => {
  const wrapper = await setupLedger(narrow)
  try {
    await flushPromises()
    if (narrow) {
      await wrapper.findAll('button').find(button => button.text().startsWith('更多筛选'))!.trigger('click')
      await flushPromises()
    }
    const select = wrapper.getComponent(ElSelect)
    await select.get('.el-select__wrapper').trigger('click')
    const options = select.findAllComponents(ElOption)
    expect(options.map(option => option.props('label'))).toEqual(['华东管材', '华南五金'])
    await options[1]!.trigger('click')
    expect(select.text()).toContain('华南五金')
    await wrapper.get('form[aria-label="往来明细筛选"]').trigger('submit'); await flushPromises()
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith({ month: '2026-12', supplier_id: 'supplier-2', page: 1, page_size: 50 },
      expect.any(AbortSignal))
  } finally { wrapper.unmount() }
})

it.each([undefined, 'supplier-1'])('登记付款直接列出有往来记录的选项（预选 %s）', async supplierId => {
  const wrapper = await setupLedger(false, supplierId)
  try {
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '登记付款')!.trigger('click')
    await flushPromises()
    const select = wrapper.getComponent(SupplierSettlementForm).getComponent(ElSelect)
    if (supplierId) expect(select.text()).toContain('华东管材')
    await select.get('.el-select__wrapper').trigger('click')
    const options = select.findAllComponents(ElOption)
    expect(options.map(option => option.props('label'))).toEqual(['华东管材', '华南五金'])
    await options[1]!.trigger('click')
    expect(select.props('modelValue')).toBe('supplier-2')
    expect(select.text()).toContain('华南五金')
  } finally { wrapper.unmount() }
})

it('同名加工厂按加工厂编号筛选，并可从明细回到手录应付', async () => {
  const factory: SupplierLedgerOption = {
    id: 'supplier-1', party_type: 'FACTORY', supplier_name: '华东管材', supplier_number: 'JG01',
  }
  const wrapper = await setupLedger(false, undefined, factory)
  try {
    await flushPromises()
    const select = wrapper.getComponent(ElSelect)
    await select.get('.el-select__wrapper').trigger('click')
    const factoryOption = select.findAllComponents(ElOption).find(row => row.props('label') === '华东管材（加工厂）')!
    await factoryOption.trigger('click')
    await wrapper.get('form[aria-label="往来明细筛选"]').trigger('submit')
    await flushPromises()
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-12', factory_id: 'supplier-1', page: 1, page_size: 50 }, expect.any(AbortSignal),
    )
    expect(wrapper.findAll('button').some(row => row.text() === '登记付款')).toBe(false)
    vi.mocked(fetchSupplierLedgerEntries).mockResolvedValue({
      data: [{
        id: 'line-1', entry_kind: 'MANUAL', type_display: '手录应付', business_date: '2026-12-03',
        outsource_payable_id: null, order_number: '',
        document_id: null, payable_id: null, manual_id: 'manual-1', source_number: '货-268',
        number: 'SL-100', status: 'CONFIRMED', status_display: '已确认', amount: '80.00',
        paid_amount: null, offset_amount: null, inbound_date: null, confirmed_date: '2026-12-03',
        confirmed_by: '财务', purchase_order_id: null, purchase_order_number: '', inbound_id: null,
        inbound_number: '', production_task_id: null, production_task_number: '', material: '加工件',
        specification: '', quantity: '10', unit: '件', unit_price: '8',
      }],
      meta: { supplier_name: '华东管材', page: 1, page_size: 50, total: 1, total_pages: 1 },
    })
    await wrapper.vm.$router.push({ name: 'finance-supplier-ledger', query: { month: '2026-12', detail: 'factory:supplier-1' } })
    await flushPromises()
    expect(fetchSupplierLedgerEntries).toHaveBeenLastCalledWith(
      { month: '2026-12', factory_id: 'supplier-1', page: 1, page_size: 50 }, expect.any(AbortSignal),
    )
    const link = wrapper.findAll('a').find(element => element.text() === 'SL-100')
    expect(link?.attributes('href')).toBe('/payables?source=manual&manual_id=manual-1')
  } finally { wrapper.unmount() }
})


it('有已确认外发应付的加工厂可从往来登记付款，预选本厂而非同名材料商', async () => {
  const factory: SupplierLedgerOption = {
    id: 'supplier-1', party_type: 'FACTORY', supplier_name: '华东管材', supplier_number: 'JG01', can_settle: true,
  }
  const wrapper = await setupLedger(false, undefined, factory)
  try {
    await wrapper.vm.$router.push({ name: 'finance-supplier-ledger', query: { month: '2026-12', factory_id: factory.id } })
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '登记付款')!.trigger('click')
    await flushPromises()
    const select = wrapper.getComponent(SupplierSettlementForm).getComponent(ElSelect)
    expect(select.props('modelValue')).toBe('factory:supplier-1')
    expect(select.text()).toContain('华东管材（加工厂）')
  } finally { wrapper.unmount() }
})

it('加工厂申请按本厂的外发应付和归属月选款，提交真实外发单据编号', async () => {
  const factory: SupplierLedgerOption = {
    id: 'same-id', party_type: 'FACTORY', supplier_name: '同名工厂', supplier_number: 'W001',
  }
  const get = vi.spyOn(apiClient, 'get').mockResolvedValue({ data: { data: [{
    month: '2026-12', current_balance: '192.00', occupied_amount: '0.00', requestable_amount: '192.00',
    payables: [{ id: 'outsource-1', number: 'WFYF1', payable_kind: 'OUTSOURCE', inbound_date: '2026-12-01',
      confirmed_amount: '192.00', current_balance: '192.00', offset_amount: '0.00', occupied_amount: '0.00',
      requestable_amount: '192.00', payment_term_months: 1, due_month: '2027-01' }],
  }] } })
  const post = vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { data: { id: 'app-1', number: 'FKSQ1' } } })
  const wrapper = mount(SupplierPaymentApplicationForm, {
    props: { initialSupplier: 'factory:same-id', suppliers: [
      { ...factory, party_type: 'SUPPLIER', supplier_name: '材料商' }, factory,
    ], loadingSuppliers: false },
    global: { plugins: [ElementPlus], stubs: { AppWindowDialog: { template: '<div><slot/><slot name="footer"/></div>' } } },
  })
  try {
    await flushPromises()
    expect(get).toHaveBeenCalledWith('/api/v1/finance/supplier-payment-applications/eligible-payables/', {
      params: { factory_id: factory.id, due_through_month: undefined }, signal: expect.any(AbortSignal),
    })
    await wrapper.get('.month-toggle').trigger('click')
    expect(wrapper.get('table[aria-label="2026-12 外发应付明细"]').text()).toContain('WFYF1')
    await wrapper.get('.month-row input[type="checkbox"]').setValue(true)
    await wrapper.get('[id="supplier-payment-application"]').trigger('submit')
    await flushPromises()
    expect(post).toHaveBeenCalledWith('/api/v1/finance/supplier-payment-applications/', {
      factory_id: factory.id, applied_on: expect.any(String), payee: '同名工厂', note: '',
      lines: [{ payable_id: 'outsource-1', amount: '192.00' }],
    }, { headers: { 'Idempotency-Key': expect.any(String) } })
  } finally { wrapper.unmount(); get.mockRestore(); post.mockRestore() }
})

it('申请超出单位净额时可直接改小金额再提交，不必刷新重选', async () => {
  const supplier: SupplierLedgerOption = { id: 'supplier-1', supplier_name: '华东管材', supplier_number: 'GYS01' }
  const get = vi.spyOn(apiClient, 'get').mockResolvedValue({ data: { data: [{
    month: '2026-12', current_balance: '100.00', occupied_amount: '0.00', requestable_amount: '100.00',
    payables: [{ id: 'manual-1', number: 'CGYF1', payable_kind: 'MANUAL', inbound_date: '2026-12-01',
      confirmed_amount: '100.00', current_balance: '100.00', offset_amount: '0.00', occupied_amount: '0.00',
      requestable_amount: '100.00', payment_term_months: 1, due_month: '2027-01' }],
  }] } })
  const message = '该单位有扣款或重复应付尚未冲减，本次最多可付 90.00 元，请调整金额。'
  const post = vi.spyOn(apiClient, 'post')
    .mockRejectedValueOnce(new AxiosError('conflict', undefined, undefined, undefined, {
      status: 409, data: { error: { code: 'PARTY_NET_AMOUNT_EXCEEDED', message } },
    } as AxiosResponse))
    .mockResolvedValueOnce({ data: { data: { id: 'app-1', number: 'FKSQ1' } } })
  const wrapper = mount(SupplierPaymentApplicationForm, {
    props: { initialSupplier: 'supplier-1', suppliers: [supplier], loadingSuppliers: false },
    global: { plugins: [ElementPlus], stubs: { AppWindowDialog: { template: '<div><slot/><slot name="footer"/></div>' } } },
  })
  try {
    await flushPromises()
    await wrapper.get('.month-toggle').trigger('click')
    await wrapper.get('.month-row input[type="checkbox"]').setValue(true)
    const form = wrapper.get('[id="supplier-payment-application"]')
    await form.trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain(message)
    expect(wrapper.text()).not.toContain('刷新可申请额')
    await wrapper.get('input[aria-label="CGYF1 本次申请金额"]').setValue('90.00')
    await form.trigger('submit')
    await flushPromises()
    expect(post.mock.calls[1]?.[1]).toMatchObject({ lines: [{ payable_id: 'manual-1', amount: '90.00' }] })
    expect(wrapper.emitted('saved')).toEqual([['app-1']])
  } finally { wrapper.unmount(); get.mockRestore(); post.mockRestore() }
})

it('单位类型和只看有欠款由接口筛选，切换后回到第一页', async () => {
  const wrapper = await setupLedger(false)
  try {
    await wrapper.vm.$router.push({ name: 'finance-supplier-ledger', query: { month: '2026-12', page: '2' } })
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '加工厂')!.trigger('click')
    await flushPromises()
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-12', party_type: 'FACTORY', page: 1, page_size: 50 }, expect.any(AbortSignal))
    await wrapper.get('input[type="checkbox"]').setValue(true)
    await flushPromises()
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-12', party_type: 'FACTORY', with_balance: true, page: 1, page_size: 50 }, expect.any(AbortSignal))
  } finally { wrapper.unmount() }
})

it('筛不到往来单位时可清除筛选并保留月份，本来没有数据时不提示清除', async () => {
  const wrapper = await setupLedger(false, 'supplier-1')
  const clear = () => wrapper.findAll('button').find(button => button.text() === '清除筛选')
  try {
    await wrapper.vm.$router.push({ name: 'finance-supplier-ledger', query: { month: '2026-11', supplier_id: 'supplier-1', party_type: 'FACTORY', with_balance: '1' } })
    await flushPromises()
    expect(wrapper.text()).toContain('没有匹配的往来单位')
    await clear()!.trigger('click'); await flushPromises()
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith({ month: '2026-11', page: 1, page_size: 50 }, expect.any(AbortSignal))
    expect(wrapper.text()).toContain('暂无往来记录')
    expect(clear()).toBeUndefined()
  } finally { wrapper.unmount() }
})
