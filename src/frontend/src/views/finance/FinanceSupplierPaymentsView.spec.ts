import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, expect, it, vi } from 'vitest'
import { fetchSupplierDuePayables, fetchSupplierPaymentSuppliers } from '@/api/financeSupplierPayments'
import FinanceSupplierPaymentsView from './FinanceSupplierPaymentsView.vue'

vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({
  identityReady: true, user: null, hasPermission: (permission: string) => permission === 'finance.view_supplierpayment',
}) }))
vi.mock('@/api/financeSupplierPayments', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/financeSupplierPayments')>(),
  fetchSupplierDuePayables: vi.fn(), fetchSupplierPaymentSuppliers: vi.fn(),
}))

afterEach(() => vi.unstubAllGlobals())

it('按单位筛不到数据时可清除筛选并保留月份，本来没有数据时不提示清除', async () => {
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })))
  vi.mocked(fetchSupplierPaymentSuppliers).mockResolvedValue([])
  vi.mocked(fetchSupplierDuePayables).mockResolvedValue({ data: [], meta: { page: 1, page_size: 50, total: 0, total_pages: 1 } } as never)
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { name: 'finance-supplier-payments', path: '/', component: FinanceSupplierPaymentsView },
  ] })
  await router.push({ name: 'finance-supplier-payments', query: { tab: 'due', month: '2026-11', supplier_id: 'supplier-1' } })
  const wrapper = mount(FinanceSupplierPaymentsView, { global: { plugins: [router, ElementPlus] } })
  try {
    await flushPromises()
    expect(wrapper.text()).toContain('没有匹配的到期货款')
    await wrapper.findAll('button').find(button => button.text() === '清除筛选')!.trigger('click')
    await flushPromises()
    expect(fetchSupplierDuePayables).toHaveBeenLastCalledWith({ month: '2026-11', page: 1, page_size: 50 }, expect.any(AbortSignal))
    expect(wrapper.text()).toContain('暂无到期可申请货款')
    expect(wrapper.text()).not.toContain('清除筛选')
  } finally { wrapper.unmount() }
})
