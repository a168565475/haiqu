import { flushPromises } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import { mountListPage } from '@/test/list-page';
import SupplierList from './index.vue';

vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }));
vi.mock('@/api/businessPurchasing');

it('评分画成星星，没评过的不画', async () => {
  const supplier = { id: 's1', full_name: '一号工厂', quality: 4, price: null, delivery: 1, cooperation: 5 };
  vi.mocked(api.fetchBizSuppliers).mockResolvedValue({ data: [supplier], meta: { total: 1, total_pages: 1 } } as never);
  const { wrapper } = await mountListPage(SupplierList, '/list', []);
  await flushPromises();
  const rates = wrapper
    .findAllComponents({ name: 'ElRate' })
    .map(item => [item.props('modelValue'), item.props('disabled')]);
  expect(rates).toEqual([
    [4, true],
    [1, true],
    [5, true]
  ]);
  wrapper.unmount();
});

it('默认按综合排，点表头换成单项，再点反过来', async () => {
  vi.mocked(api.fetchBizSuppliers).mockResolvedValue({ data: [], meta: { total: 0, total_pages: 1 } } as never);
  const { wrapper } = await mountListPage(SupplierList, '/list', []);
  await flushPromises();
  const orderings = () =>
    vi.mocked(api.fetchBizSuppliers).mock.calls.map(([query]) => (query as { ordering: string }).ordering);
  expect(orderings().at(-1)).toBe('-overall');
  const header = wrapper.findAll('th').find(item => item.text().startsWith('价格'))!;
  await header.trigger('click');
  await flushPromises();
  expect(orderings().at(-1)).toBe('-price');
  await header.trigger('click');
  await flushPromises();
  expect(orderings().at(-1)).toBe('price');
  wrapper.unmount();
});
