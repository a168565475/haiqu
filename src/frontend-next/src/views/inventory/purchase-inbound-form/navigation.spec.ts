import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import RowActions from '@/components/list/row-actions.vue';
import { inventoryRoutes } from '@/router/modules/inventory';
import { procurementRoutes } from '@/router/modules/procurement';
import { workshopRoutes } from '@/router/modules/workshop';
import { button } from '@/test/list-page';
import InboundList from '../purchase-inbound-list/index.vue';
import { mountInboundForm } from './spec-support';

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7 },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    hasPermission: () => true
  })
}));
vi.mock('@/api/inventory', () => ({
  fetchProcurementInboundOrders: vi.fn(),
  fetchMaterialReceivingOptions: vi.fn().mockResolvedValue({ warehouses: [], zones: [] }),
  fetchEligibleMaterialPurchaseOrders: vi.fn().mockResolvedValue([]),
  fetchEligibleMaterialLinesWithVersion: vi.fn().mockResolvedValue({ data: [], etag: '"v1"' }),
  createMaterialReceiving: vi.fn()
}));

const order = {
  id: 'order-1',
  order_number: 'CG-1',
  source_type: 'SAMPLE',
  receiving_status: 'PENDING_RECEIPT',
  workflow_status: 'WAITING_RECEIVING',
  remaining_line_count: 1,
  return_status: 'NONE',
  supplier_names: [],
  product_summary: [],
  supplier_summary: [],
  receiving_sections: []
};
const page = { template: '<div />' };

async function openAt(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/purchase-inbound', name: 'purchase-inbounds', component: page },
      { path: '/purchase-inbound/:id/details', name: 'purchase-inbound-detail', component: page },
      { path: '/purchase-inbound/order/:purchaseOrderId', name: 'material-purchase-inbound', component: page }
    ]
  });
  await router.push(path);
  return router;
}
async function openList(row: object) {
  vi.mocked(api.fetchProcurementInboundOrders).mockResolvedValue([row] as never);
  const router = await openAt('/purchase-inbound');
  const wrapper = mount(InboundList, { global: { plugins: [router, ElementPlus] } });
  await flushPromises();
  return { router, wrapper };
}

describe('采购入库使用当前应用的路由', () => {
  beforeEach(() => localStorage.clear());

  it('从列表打开明细和入库办理页', async () => {
    const { router, wrapper } = await openList(order);
    const actions = wrapper.getComponent(RowActions);
    actions.vm.$emit('select', 'detail');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/purchase-inbound/order-1/details');
    actions.vm.$emit('select', 'receive');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/purchase-inbound/order/order-1');
    wrapper.unmount();
  });

  it('办理页取消后返回列表', async () => {
    const router = await openAt('/purchase-inbound/order/order-1');
    const wrapper = mountInboundForm({ plugins: [router] });
    await flushPromises();
    await button(wrapper, '取消').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe('/purchase-inbound');
    wrapper.unmount();
  });

  it.each([
    [inventoryRoutes, 'purchase-inbounds', '/purchase-inbound', '仓库管理', '采购入库'],
    [inventoryRoutes, 'purchase-returns', '/purchase-returns', '仓库管理', '退货明细'],
    [workshopRoutes, 'material-issues', '/workshop/material-issues', '仓库管理', '车间领料'],
    [procurementRoutes, 'purchase-return-records', '/purchase-return-records', '采购管理', '退货记录']
  ])('$1 保留旧路径和所属菜单', (...[routes, name, path, group, label]) => {
    const route = routes.find(item => item.name === name);
    expect(route?.path).toBe(path);
    expect(route?.meta?.headerTitle).toBe(`${group} / ${label}`);
    expect((route?.meta?.breadcrumbs as Array<{ label: string }>)[0]?.label).toBe(group);
  });
});
