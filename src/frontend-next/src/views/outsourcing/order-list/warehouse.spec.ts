import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import RowActions from '@/components/list/row-actions.vue';
import { rowActionKeys } from '@/test/list-page';
import OrderList from './index.vue';

/** 仓库「委外管理」：同一列表，只办理发料和入库 */
const api = vi.hoisted(() => ({ list: vi.fn(), options: vi.fn() }));
const permissions = vi.hoisted(() => ({ superuser: true, values: [] as string[] }));
vi.mock('@/api/unifiedOutsourcing', async original => ({
  ...(await original<object>()),
  fetchUnifiedOutsourcingOrders: api.list,
  fetchUnifiedOutsourcingOptions: api.options
}));
vi.mock('@/components/outsourcing/OutsourcingPrintDialog.vue', () => ({
  default: { name: 'PrintDialog', template: '<div />' }
}));
vi.mock('@/components/outsourcing/WarehouseOutsourcingActionDialog.vue', () => ({
  default: {
    name: 'ActionDialog',
    props: ['record', 'action'],
    emits: ['closed', 'updated'],
    template: '<div data-testid="action-dialog" />'
  }
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: permissions.superuser },
    hasPermission: (name: string) => permissions.values.includes(name)
  })
}));

const row = {
  id: 'order-1',
  order_number: 'WW-001',
  row_key: 'TUBE:order-1',
  record_type: 'TUBE',
  is_plan: true,
  source_kind: 'TUBE_METAL',
  source_label: '管材五金',
  detail_access: 'TUBE',
  production_task_number: 'HT-001',
  product: { product_name: '折叠椅', material: 'PE' },
  product_count: 1,
  craft: { name: '喷塑' },
  factory_names: ['加工厂'],
  factory_count: 1,
  planned_amount: '12.5000',
  status: 'PROCESSING',
  status_display: '加工中',
  warehouse_actions: ['dispatch', 'return'] as string[]
};

let wrapper: VueWrapper;
let router: Router;
async function open(fields: Record<string, unknown> = {}) {
  api.list.mockResolvedValue({ data: [{ ...row, ...fields }], meta: { total: 1 } });
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/warehouse/outsourcing',
        component: { render: () => null },
        meta: { outsourcingWorkspace: 'warehouse' }
      }
    ]
  });
  await router.push('/warehouse/outsourcing');
  vi.spyOn(router, 'push').mockResolvedValue(undefined);
  wrapper = mount(OrderList, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}
const select = async (key: string) => {
  wrapper.getComponent(RowActions).vm.$emit('select', key);
  await flushPromises();
};
const dialog = () => wrapper.findComponent({ name: 'ActionDialog' });

beforeEach(() => {
  setActivePinia(createPinia());
  vi.resetAllMocks();
  permissions.superuser = true;
  permissions.values = [];
  api.options.mockResolvedValue({ statuses: [], crafts: [], factories: [], source_groups: [] });
});
afterEach(() => wrapper.unmount());

it('按服务端给出的动作显示办理入口，没有建单入口和金额', async () => {
  permissions.superuser = false;
  permissions.values = ['outsourcing.confirm_return_outsourcingorder'];
  await open({ warehouse_actions: ['return'] });
  expect(wrapper.get('h1').text()).toBe('委外管理');
  expect(wrapper.text()).not.toMatch(/新建(管材|车缝|丝印)外发单|加工厂管理|计划金额/);
  expect(api.list).toHaveBeenCalledWith(expect.objectContaining({ warehouse_stage: 'all' }));
  expect(api.options).toHaveBeenCalledWith(true);
  expect(rowActionKeys(wrapper)).toEqual(['return', 'detail']);
  await select('return');
  expect(dialog().props()).toMatchObject({ record: { id: 'order-1', is_plan: true }, action: 'return' });
  expect(router.push).not.toHaveBeenCalled();
});

it('查看进入仓库下的外发单详情，不提供打印、删除和撤销', async () => {
  await open({ warehouse_actions: ['dispatch'] });
  expect(rowActionKeys(wrapper)).toEqual(['dispatch', 'detail']);
  expect(wrapper.get('tbody a').attributes('href')).toBe('/warehouse/outsourcing/tube/order-1');
  await select('print-processing');
  expect(wrapper.findComponent({ name: 'PrintDialog' }).exists()).toBe(false);
  await select('detail');
  expect(router.push).toHaveBeenCalledExactlyOnceWith('/warehouse/outsourcing/tube/order-1');
});

it('办理成功刷新当前列表，关闭后可办理另一项', async () => {
  await open();
  await select('dispatch');
  expect(dialog().props('action')).toBe('dispatch');
  // 正在办理时不能再开另一项
  await select('return');
  expect(dialog().props('action')).toBe('dispatch');
  dialog().vm.$emit('updated');
  await flushPromises();
  expect(api.list).toHaveBeenCalledTimes(2);
  dialog().vm.$emit('closed');
  await flushPromises();
  expect(dialog().exists()).toBe(false);
  await select('return');
  expect(dialog().props('action')).toBe('return');
  expect(router.push).not.toHaveBeenCalled();
});

it('加工厂待交为零时保留发料，不能办理入库', async () => {
  await open({ plan_summary: { receivable_quantity: '0', receipt_progress: 0, dispatch_progress: 0 } });
  expect(rowActionKeys(wrapper)).toEqual(['dispatch', 'detail']);
  await select('return');
  expect(dialog().exists()).toBe(false);
  wrapper.unmount();
  await open({ plan_summary: { receivable_quantity: '1' } });
  expect(rowActionKeys(wrapper)).toEqual(['dispatch', 'return', 'detail']);
});

it.each([
  'outsourcing.view_outsourcingorder',
  'outsourcing.manage_cutpieceprinting',
  'material_issues.create_metalprocessingoriginalhandoff',
  'material_issues.confirm_metalprocessingexternalhandoff'
])('只有 %s 时不开放仓库委外管理', async permission => {
  permissions.superuser = false;
  permissions.values = [permission];
  await open();
  expect(api.list).not.toHaveBeenCalled();
  expect(api.options).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain('暂无委外管理操作权限');
});

it('后端拒绝时提示没有操作权限', async () => {
  const response = { status: 403, data: {} } as never;
  await open();
  api.list.mockRejectedValueOnce(new AxiosError('forbidden', undefined, undefined, undefined, response));
  await wrapper
    .findAll('button')
    .find(button => button.text() === '刷新')!
    .trigger('click');
  await flushPromises();
  expect(wrapper.text()).toContain('暂无委外管理操作权限');
});

it('“只看要发料或入库的”只发给仓库列表，从菜单角标进来时已经勾上', async () => {
  await open();
  expect(api.list.mock.lastCall![0].waiting).toBeUndefined();
  await wrapper.get('.el-checkbox input').setValue(true);
  await flushPromises();
  expect(api.list.mock.lastCall![0].waiting).toBe(true);
  expect(router.currentRoute.value.query.waiting).toBe('1');
});
