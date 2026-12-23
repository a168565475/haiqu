import { flushPromises } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import {
  fetchSupplierDuePayables,
  fetchSupplierPaymentApplications,
  fetchSupplierPaymentSuppliers
} from '@/api/financeSupplierPayments';
import { mountFinance } from '../shared/spec-support';
import FinanceSupplierPaymentsView from './index.vue';

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    identityReady: true,
    user: null,
    hasPermission: (permission: string) => permission === 'finance.view_supplierpayment'
  })
}));
vi.mock('@/api/financeSupplierPayments', async importOriginal => ({
  ...(await importOriginal<typeof import('@/api/financeSupplierPayments')>()),
  fetchSupplierDuePayables: vi.fn(),
  fetchSupplierPaymentApplications: vi.fn(),
  fetchSupplierPaymentSuppliers: vi.fn()
}));

it('按单位筛不到数据时可清除筛选并保留月份，本来没有数据时不提示清除', async () => {
  vi.mocked(fetchSupplierPaymentSuppliers).mockResolvedValue([]);
  vi.mocked(fetchSupplierDuePayables).mockResolvedValue({
    data: [],
    meta: { page: 1, page_size: 50, total: 0, total_pages: 1 }
  } as never);
  const { wrapper } = await mountFinance(FinanceSupplierPaymentsView, {
    name: 'finance-supplier-payments',
    url: '/list?tab=due&month=2026-11&supplier_id=supplier-1'
  });
  try {
    expect(wrapper.text()).toContain('没有匹配的到期货款');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '清除筛选')!
      .trigger('click');
    await flushPromises();
    expect(fetchSupplierDuePayables).toHaveBeenLastCalledWith(
      { month: '2026-11', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
    expect(wrapper.text()).toContain('暂无到期可申请货款');
    expect(wrapper.text()).not.toContain('清除筛选');
  } finally {
    wrapper.unmount();
  }
});

it('页签已经打开时点到期货款链接，按链接里的月份和单位显示，切走后清掉地址栏参数', async () => {
  vi.mocked(fetchSupplierPaymentSuppliers).mockResolvedValue([]);
  vi.mocked(fetchSupplierDuePayables).mockResolvedValue({
    data: [],
    meta: { page: 1, page_size: 50, total: 0, total_pages: 1 }
  } as never);
  vi.mocked(fetchSupplierPaymentApplications).mockResolvedValue({
    data: [],
    meta: { page: 1, page_size: 50, total: 0, total_pages: 1 }
  } as never);
  const { wrapper, router } = await mountFinance(FinanceSupplierPaymentsView, { name: 'finance-supplier-payments' });
  try {
    expect(wrapper.text()).toContain('暂无付款申请');
    await router.push('/list?tab=due&month=2026-10&factory_id=factory-1');
    await flushPromises();
    expect(fetchSupplierDuePayables).toHaveBeenLastCalledWith(
      { month: '2026-10', factory_id: 'factory-1', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
    await wrapper
      .findAll('button')
      .find(button => button.text() === '付款申请')!
      .trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/list');
    expect(wrapper.text()).toContain('暂无付款申请');
  } finally {
    wrapper.unmount();
  }
});
