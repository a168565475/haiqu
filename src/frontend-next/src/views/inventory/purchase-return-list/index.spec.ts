import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/purchaseReturns';
import PurchaseReturnConfirmDialog from '@/components/procurement/PurchaseReturnConfirmDialog.vue';
import { button } from '@/test/list-page';
import PurchaseReturnList from './index.vue';

const auth = vi.hoisted(() => ({ permissions: [] as string[] }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (permission: string) => auth.permissions.includes(permission),
    moduleCan: (permission: string) => auth.permissions.includes(permission)
  })
}));
vi.mock('@/api/purchaseReturns', () => ({
  fetchPurchaseReturns: vi.fn(),
  fetchReturnOptions: vi.fn(),
  fetchPurchaseReturn: vi.fn(),
  advancePurchaseReturn: vi.fn()
}));

const record = {
  id: 'return-1',
  return_number: 'TH01',
  status: 'QUALITY_GENERATED',
  lines: [{ id: 'line-1', part_name: '螺钉', quantity: '1' }]
};
let wrapper: VueWrapper;
let router: Router;

async function open(url: string) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: ['purchase-returns', 'purchase-inbounds', 'purchase-orders'].map(name => ({
      path: `/${name}`,
      name,
      component: { render: () => null }
    }))
  });
  await router.push(url);
  wrapper = mount(PurchaseReturnList, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}
const lastQuery = () => vi.mocked(api.fetchPurchaseReturns).mock.lastCall![0];

beforeEach(() => {
  vi.resetAllMocks();
  auth.permissions = ['inventory.receive_material'];
  vi.mocked(api.fetchPurchaseReturns).mockResolvedValue({ data: [record], meta: { total: 1 } } as never);
  vi.mocked(api.fetchReturnOptions).mockResolvedValue({ suppliers: [] });
});
afterEach(() => wrapper.unmount());

describe('仓库的退货明细', () => {
  it('只跟踪未完成的退货：有采购权限也不能在仓库侧确认', async () => {
    auth.permissions = [
      'inventory.receive_material',
      'procurement.view_purchaseorder',
      'access_control.confirm_purchasereturn',
      'access_control.complete_purchasereturn'
    ];
    await open('/purchase-returns');
    const row = wrapper.get('.el-table__row');
    expect(row.text()).toContain('仅跟踪');
    expect(row.findAll('button').map(item => item.text())).not.toContain('确认');
    expect(api.fetchPurchaseReturn).not.toHaveBeenCalled();
  });

  it('读取全部采购范围，供应商选项也不限定范围', async () => {
    await open('/purchase-returns');
    expect(lastQuery()).not.toHaveProperty('purchase_scope');
    expect(api.fetchReturnOptions).toHaveBeenCalledExactlyOnceWith();
  });

  it('从采购入库进来只看这张采购单，可返回采购入库', async () => {
    await open('/purchase-returns?purchase_order_id=order-1&from=inbound');
    expect(lastQuery()).toMatchObject({ purchase_order_id: 'order-1', page: 1, page_size: 50 });
    expect(wrapper.text()).toContain('品质与退货明细');
    await button(wrapper, '返回采购入库').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.name).toBe('purchase-inbounds');
  });

  it('已完成的退货可以查看明细', async () => {
    vi.mocked(api.fetchPurchaseReturns).mockResolvedValue({
      data: [{ ...record, status: 'COMPLETED' }],
      meta: { total: 1 }
    } as never);
    await open('/purchase-returns');
    await button(wrapper, '查看').trigger('click');
    expect(wrapper.findComponent(PurchaseReturnConfirmDialog).props()).toMatchObject({ visible: true, action: 'view' });
  });

  it('没有权限时不请求数据', async () => {
    auth.permissions = [];
    await open('/purchase-returns');
    expect(wrapper.text()).toContain('无权查看退货明细');
    expect(api.fetchPurchaseReturns).not.toHaveBeenCalled();
  });
});
