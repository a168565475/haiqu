import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { LocationQueryRaw, Router } from 'vue-router';
import ElementPlus, { ElDropdown, ElMessage, ElOption, ElPagination, ElSelect } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { pageInstanceKey } from '@/utils/pageInstanceKey';
import WarehouseConfigurationDialogs from '@/components/inventory/WarehouseConfigurationDialogs.vue';
import AssemblyFinishedReceiptDialog from '../AssemblyFinishedReceiptDialog.vue';
import AssemblyPlanPicker from '../AssemblyPlanPicker.vue';
import InboundRecords from '../finished-inbound-records/index.vue';
import FinishedList from './index.vue';

const api = vi.hoisted(() => ({
  overview: vi.fn(),
  stock: vi.fn(),
  receipts: vi.fn(),
  records: vi.fn(),
  options: vi.fn(),
  warehouses: vi.fn(),
  zones: vi.fn(),
  locations: vi.fn()
}));
const offTask = vi.hoisted(() => ({ open: vi.fn() }));
const auth = vi.hoisted(() => ({ hasPermission: vi.fn(), identityGeneration: 1, user: { is_superuser: false } }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/finishedOverview', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchFinishedOverview: api.overview
}));
vi.mock('@/views/inventory/finished-list/overview/modules/monthly-chart.vue', () => ({
  default: { template: '<i />' }
}));
vi.mock('@/api/inventory', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchFinishedGoodsInventory: api.stock,
  fetchFinishedGoodsFilterOptions: api.options,
  fetchReceipts: api.receipts,
  fetchWarehouses: api.warehouses,
  fetchZones: api.zones,
  fetchLocations: api.locations
}));
vi.mock('@/api/finishedReceipts', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchFinishedRecords: api.records
}));

const DialogStub = {
  props: ['modelValue', 'title'],
  template: '<section v-if="modelValue" role="dialog"><h1>{{ title }}</h1><slot /><slot name="footer" /></section>'
};
const page = { template: '<div />' };
const keywordInput = 'input[placeholder="任务单号、品名、货号、颜色"]';
let wrapper: VueWrapper;
let router: Router;

async function render(query: LocationQueryRaw = { tab: 'stock' }) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/inventory/finished-goods', name: 'finished-goods-inventory', component: FinishedList },
      { path: '/inventory/outbound/new', name: 'finished-goods-outbound-new', component: page }
    ]
  });
  await router.push({ name: 'finished-goods-inventory', query });
  vi.spyOn(router, 'push');
  wrapper = mount(
    {
      setup: () => ({ pageInstanceKey }),
      template:
        '<RouterView v-slot="{ Component, route }"><div :key="pageInstanceKey(route, 1)"><component :is="Component" /></div></RouterView>'
    },
    {
      global: {
        plugins: [ElementPlus, router],
        stubs: {
          ElDialog: true,
          AppWindowDialog: DialogStub,
          AssemblyPlanPicker: true,
          AssemblyFinishedReceiptDialog: true,
          OffTaskDialog: { name: 'OffTaskDialog', methods: { open: offTask.open }, template: '<i />' }
        }
      }
    }
  );
  await flushPromises();
}
const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
async function click(text: string) {
  await button(text)!.trigger('click');
  await flushPromises();
}
/** 仓库能直接入库时先选“生产任务单”还是“不在任务单里” */
async function startInbound(kind = 'task') {
  const entry = wrapper.findAllComponents(ElDropdown).find(item => item.text().includes('成品入库'));
  if (entry) entry.vm.$emit('command', kind);
  else await button('成品入库')!.trigger('click');
  await flushPromises();
}
async function choose(index: number, value: string) {
  const select = wrapper.findAllComponents(ElSelect)[index];
  select.vm.$emit('update:modelValue', value);
  select.vm.$emit('change', value);
  await flushPromises();
}
const activeTab = () => wrapper.get('[role="tab"][aria-selected="true"]').text();
const instanceId = () => wrapper.getComponent(FinishedList).vm.$.uid;

beforeEach(() => {
  vi.resetAllMocks();
  auth.hasPermission.mockReturnValue(true);
  api.overview.mockResolvedValue({
    as_of: '2026-12-30',
    week_start: '2026-12-28',
    week_end: '2027-01-03',
    stock: { total: 0, orders: 0, old: 0, extra: 0, unknown: 0, ages: [], places: [] },
    periods: [],
    orders: [],
    closed_orders: [],
    old_stock: [],
    shipped: null
  });
  api.stock.mockResolvedValue({ results: [], count: 0 });
  api.records.mockResolvedValue({ items: [], total: 0 });
  api.options.mockResolvedValue({ warehouses: [], zones: [] });
  api.warehouses.mockResolvedValue([]);
  api.zones.mockResolvedValue([]);
  api.locations.mockResolvedValue([]);
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

it('整单显示两款数量，查看库位和直接出库沿用已查询的仓库、库区', async () => {
  const products = ['藏青', '深灰'].map((actual_color, index) => ({
    actual_color,
    product_name: '扶手椅',
    quantity: index ? 3200 : 1800,
    unit_name: '张'
  }));
  const row = {
    inventory_key: 'k',
    task_number: 'HT26226',
    production_task_id: 'task1',
    products,
    product_name: '扶手椅',
    inventory_quantity: 5000,
    unit_name: '张',
    receipt_ids: ['a', 'b']
  };
  api.stock.mockResolvedValue({ count: 1, results: [row] });
  api.receipts.mockResolvedValue(
    products.map((item, index) => ({
      ...item,
      id: String(index),
      receipt_number: `CPRK-${index}`,
      location_number: `A1-${index}`,
      remaining_quantity: item.quantity
    }))
  );
  await render();
  expect(api.stock).toHaveBeenCalledWith(expect.objectContaining({ page_by: 'task', exclude_sample: true }));
  await choose(0, 'w');
  await choose(1, 'z');
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ warehouse_id: 'w', zone_id: 'z' }));
  // 改了筛选还没查询，查看和出库仍按当前结果的范围
  wrapper.findAllComponents(ElSelect)[1].vm.$emit('update:modelValue', '');
  await flushPromises();
  expect(wrapper.findAll('tbody tr')).toHaveLength(1);
  expect(wrapper.get('.product-list-summary__label').text()).toBe('藏青');
  expect(wrapper.get('.product-list-summary__count').text()).toBe('+1');
  expect(wrapper.get('tbody').text()).toContain('5,000 张');
  const scope = { production_task_id: 'task1', warehouse_id: 'w', zone_id: 'z' };
  await wrapper.get('[data-action="detail"]').trigger('click');
  await flushPromises();
  expect(api.receipts).toHaveBeenCalledExactlyOnceWith(scope);
  expect(wrapper.get('[data-testid="stock-summary"]').text()).toContain('5,000 张');
  expect(wrapper.findAll('[data-testid="stock-locations"] tbody tr')).not.toHaveLength(0);
  await wrapper.get('[data-action="outbound"]').trigger('click');
  expect(router.push).toHaveBeenCalledExactlyOnceWith({ name: 'finished-goods-outbound-new', query: scope });
});

it('库位详情不列已出完的入库单，连续打开只采用最后一次', async () => {
  const rows = ['one', 'two'].map(id => ({
    inventory_key: id,
    task_number: id,
    production_task_id: id,
    products: [],
    inventory_quantity: 5,
    unit_name: '张',
    receipt_ids: [id]
  }));
  api.stock.mockResolvedValue({ count: 2, results: rows });
  let settleFirst: (value: unknown) => void = () => {};
  api.receipts.mockReturnValueOnce(
    new Promise(resolve => {
      settleFirst = resolve;
    })
  );
  api.receipts.mockResolvedValueOnce([
    { id: 'left', receipt_number: 'CPRK-LEFT', remaining_quantity: 5, unit_name: '张' },
    { id: 'gone', receipt_number: 'CPRK-GONE', remaining_quantity: 0, unit_name: '张' }
  ]);
  await render();
  const buttons = wrapper.findAll('[data-action="detail"]');
  await buttons[0].trigger('click');
  await buttons[1].trigger('click');
  await flushPromises();
  settleFirst([{ id: 'late', receipt_number: 'CPRK-LATE', remaining_quantity: 9, unit_name: '张' }]);
  await flushPromises();
  const dialog = wrapper.get('[role="dialog"]').text();
  expect(dialog).toContain('CPRK-LEFT');
  expect(dialog).not.toContain('CPRK-GONE');
  expect(dialog).not.toContain('CPRK-LATE');
});

it.each([
  [true, true, false, true],
  [true, false, false, false],
  [false, true, false, false],
  [false, true, true, false]
])('仓库直入权限 %s、确认权限 %s、装配权限 %s 时按权限选择原入口', async (direct, confirm, add, enabled) => {
  auth.hasPermission.mockImplementation(
    (code: string) =>
      (direct && code === 'inventory.direct_finishedgoodsreceipt') ||
      (confirm && code === 'inventory.confirm_finishedgoodsreceipt') ||
      (add && code === 'inventory.add_finishedgoodsreceipt')
  );
  await render();
  expect(Boolean(button('成品入库'))).toBe(enabled || add);
  expect(wrapper.findAllComponents(ElDropdown).some(item => item.text().includes('成品入库'))).toBe(enabled);
  if (!button('成品入库')) return;
  await startInbound();
  const picker = wrapper.getComponent(AssemblyPlanPicker);
  expect(picker.props('warehouseDirect')).toBe(enabled);
  picker.vm.$emit('select', 'plan-1');
  await flushPromises();
  const dialog = wrapper.getComponent(AssemblyFinishedReceiptDialog);
  expect(dialog.props('warehouseDirect')).toBe(enabled);
  dialog.vm.$emit('submitted');
  await flushPromises();
  expect(api.stock).toHaveBeenCalledTimes(enabled ? 2 : 1);
});

it('成品入库先选装配计划再填数量，都在本页弹窗里完成', async () => {
  await render();
  await startInbound();
  const picker = wrapper.getComponent(AssemblyPlanPicker);
  expect(picker.props('modelValue')).toBe(true);
  picker.vm.$emit('select', 'plan-1');
  await flushPromises();
  const dialog = wrapper.getComponent(AssemblyFinishedReceiptDialog);
  expect(dialog.props('scheduleProductId')).toBe('plan-1');
  dialog.vm.$emit('closed');
  await flushPromises();
  expect(wrapper.findComponent(AssemblyFinishedReceiptDialog).exists()).toBe(false);
  expect(wrapper.findAll('[role="tab"]').map(tab => tab.text())).toEqual(['概况', '库存汇总', '待确认入库']);
  await click('待确认入库');
  expect(wrapper.getComponent(InboundRecords).props('warehouseStatus')).toBe('PENDING');
  expect(activeTab()).toBe('待确认入库');
  expect(router.currentRoute.value.query.tab).toBe('pending');
  expect(router.push).not.toHaveBeenCalled();
});

it('选“不在任务单里”打开另一张填写表，入库后刷新库存', async () => {
  await render();
  await startInbound('off-task');
  expect(offTask.open).toHaveBeenCalledOnce();
  expect(wrapper.getComponent(AssemblyPlanPicker).props('modelValue')).toBe(false);
  wrapper.getComponent({ name: 'OffTaskDialog' }).vm.$emit('submitted');
  await flushPromises();
  expect(api.stock).toHaveBeenCalledTimes(2);
});

it('不在任务单里的库存照常能出库，按入库批次带过去', async () => {
  const row = {
    inventory_key: 'order:OLD-1',
    task_number: 'OLD-1',
    off_task: true,
    products: [],
    inventory_quantity: 5,
    unit_name: '张',
    receipt_ids: ['a', 'b']
  };
  api.stock.mockResolvedValue({ count: 1, results: [row] });
  await render();
  expect(wrapper.get('tbody').text()).toContain('OLD-1');
  await wrapper.get('[data-action="outbound"]').trigger('click');
  expect(router.push).toHaveBeenCalledWith({
    name: 'finished-goods-outbound-new',
    query: { receipt_ids: 'a,b' }
  });
});

it('待确认栏里提交入库后只刷新待确认记录', async () => {
  await render({ tab: 'pending' });
  await startInbound();
  wrapper.getComponent(AssemblyPlanPicker).vm.$emit('select', 'plan-1');
  await flushPromises();
  wrapper.getComponent(AssemblyFinishedReceiptDialog).vm.$emit('submitted');
  await flushPromises();
  expect(api.records).toHaveBeenCalledTimes(2);
  expect(api.stock).not.toHaveBeenCalled();
});

it('待确认直达、刷新及已有页面内的地址变化保留产品筛选', async () => {
  const scope = { production_task_id: 'task-1', product_line_id: 'line-1' };
  await render({ tab: 'pending', ...scope });
  expect(activeTab()).toBe('待确认入库');
  expect(api.records).toHaveBeenLastCalledWith(expect.objectContaining({ status: 'PENDING', ...scope }));
  expect(api.stock).not.toHaveBeenCalled();
  expect(wrapper.find(keywordInput).exists()).toBe(false);
  await click('库存汇总');
  expect(router.currentRoute.value.query).toEqual({ tab: 'stock', ...scope });
  await router.push({ name: 'finished-goods-inventory', query: { tab: 'pending' } });
  await flushPromises();
  expect(wrapper.findComponent(InboundRecords).exists()).toBe(true);
});

it('来回切换页签保留父页面实例以及汇总关键词和页码', async () => {
  api.stock.mockResolvedValue({ results: [], count: 150 });
  await render();
  const uid = instanceId();
  await wrapper.get(keywordInput).setValue('保留的库存关键词');
  await wrapper.get('form').trigger('submit');
  await flushPromises();
  wrapper.getComponent(ElPagination).vm.$emit('update:current-page', 2);
  await flushPromises();
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ q: '保留的库存关键词', page: 2 }));
  const stockCalls = api.stock.mock.calls.length;

  await click('待确认入库');
  expect(router.currentRoute.value.query.tab).toBe('pending');
  expect(activeTab()).toBe('待确认入库');
  expect(instanceId()).toBe(uid);
  expect(api.stock).toHaveBeenCalledTimes(stockCalls);
  expect(api.records).toHaveBeenLastCalledWith(expect.objectContaining({ status: 'PENDING', q: '', page: 1 }));

  await click('库存汇总');
  expect(router.currentRoute.value.query.tab).toBe('stock');
  expect(instanceId()).toBe(uid);
  expect((wrapper.get(keywordInput).element as HTMLInputElement).value).toBe('保留的库存关键词');
  expect(wrapper.getComponent(ElPagination).props('currentPage')).toBe(2);
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ q: '保留的库存关键词', page: 2 }));
  expect(api.stock).toHaveBeenCalledTimes(stockCalls + 1);
});

it('入库来源或通知查询变化时按新的范围读取一次', async () => {
  await render({ tab: 'pending', schedule_product_id: 'schedule-1', product_line_id: 'line-1' });
  const uid = instanceId();
  expect(api.records).toHaveBeenLastCalledWith(
    expect.objectContaining({ schedule_product_id: 'schedule-1', product_line_id: 'line-1' })
  );
  const visit = async (scope: Record<string, string>) => {
    await router.push({ name: 'finished-goods-inventory', query: { tab: 'pending', ...scope } });
    await flushPromises();
    expect(instanceId()).toBe(uid);
    expect(api.records).toHaveBeenLastCalledWith(
      expect.objectContaining({
        schedule_product_id: scope.schedule_product_id,
        product_line_id: scope.product_line_id
      })
    );
  };
  await visit({ schedule_product_id: 'schedule-2', product_line_id: 'line-1' });
  await visit({ schedule_product_id: 'schedule-2', product_line_id: 'line-2' });
  await visit({});
  expect(api.records).toHaveBeenCalledTimes(4);
  expect(api.stock).not.toHaveBeenCalled();
});

it('勾选没有任务的旧库存，携带入库批次进入成品出库', async () => {
  const row = {
    inventory_key: 'stock-1',
    task_number: 'TASK-1',
    product_name: '成品',
    inventory_quantity: 10,
    actual_color: '黑色',
    zone_name: 'A区',
    receipt_ids: ['receipt-1']
  };
  api.stock.mockResolvedValue({ count: 1, results: [row] });
  await render();
  expect(button('批量出库')!.attributes('disabled')).toBeDefined();
  expect(wrapper.find('[data-action="outbound"]').exists()).toBe(false);
  await wrapper.get('tbody input[type="checkbox"]').setValue(true);
  await flushPromises();
  await click('批量出库');
  expect(router.push).toHaveBeenCalledWith({
    name: 'finished-goods-outbound-new',
    query: { receipt_ids: 'receipt-1' }
  });
});

it('勾选了不同任务的库存时提示，不进入出库', async () => {
  const warning = vi.spyOn(ElMessage, 'warning').mockReturnValue({} as never);
  const results = ['A', 'B'].map(id => ({
    inventory_key: id,
    task_number: id,
    production_task_id: id,
    products: [],
    inventory_quantity: 1,
    receipt_ids: [id]
  }));
  api.stock.mockResolvedValue({ count: 2, results });
  await render();
  const [first, second] = wrapper.findAll('tbody input[type="checkbox"]');
  await first.setValue(true);
  await second.setValue(true);
  await flushPromises();
  await click('批量出库');
  expect(warning).toHaveBeenCalledExactlyOnceWith('请只选择同一生产任务单或同一原单号的库存。');
  expect(router.push).not.toHaveBeenCalled();
});

it('库存首次加载、搜索、重置和翻页都在服务端排除样品', async () => {
  api.stock.mockResolvedValue({ results: [], count: 150 });
  await render();
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, page: 1 }));
  await wrapper.get(keywordInput).setValue(' 测试品号 ');
  await wrapper.get('form').trigger('submit');
  await flushPromises();
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, q: '测试品号', page: 1 }));
  await click('重置');
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, q: undefined }));
  wrapper.getComponent(ElPagination).vm.$emit('update:current-page', 2);
  await flushPromises();
  expect(api.stock).toHaveBeenLastCalledWith(expect.objectContaining({ exclude_sample: true, page: 2 }));
});

it.each(['stock', 'pending'])('%s 页签使用成品仓配置，成功保存只刷新筛选选项', async tab => {
  await render({ tab });
  const configuration = wrapper.getComponent(WarehouseConfigurationDialogs);
  expect(configuration.props('warehouseType')).toBe('FINISHED');
  expect(api.warehouses).not.toHaveBeenCalled();

  wrapper.getComponent(ElDropdown).vm.$emit('command', 'warehouse');
  await flushPromises();
  expect(api.warehouses).toHaveBeenCalledOnce();
  expect(configuration.text()).toContain('仓库信息');
  expect(configuration.text()).not.toContain('库区与库位信息');
  wrapper.getComponent(ElDropdown).vm.$emit('command', 'location');
  await flushPromises();
  expect(api.zones).toHaveBeenCalledTimes(2);
  expect(api.locations).toHaveBeenCalledTimes(2);
  expect(configuration.text()).toContain('库区与库位信息');

  api.options.mockResolvedValue({
    warehouses: [{ id: 'new-finished', warehouse_name: '新增成品仓' }],
    zones: []
  });
  configuration.vm.$emit('saved');
  await flushPromises();
  expect(api.stock).toHaveBeenCalledTimes(tab === 'stock' ? 1 : 0);
  expect(api.records).toHaveBeenCalledTimes(tab === 'stock' ? 0 : 1);
  const labels = wrapper.findAllComponents(ElOption).map(option => option.props('label'));
  expect(labels).toContain('新增成品仓');
});

it('无配置查看权限时隐藏入口，也不加载配置数据', async () => {
  auth.hasPermission.mockReturnValue(false);
  await render();
  expect(wrapper.text()).not.toContain('仓库配置');
  expect(wrapper.text()).not.toContain('批量出库');
  expect(api.warehouses).not.toHaveBeenCalled();
  expect(api.zones).not.toHaveBeenCalled();
  expect(api.locations).not.toHaveBeenCalled();
});

it('不带 tab 参数默认打开概况页签，并保留页头操作入口', async () => {
  await render({});
  expect(activeTab()).toBe('概况');
  expect(api.overview).toHaveBeenCalledOnce();
  expect(api.stock).not.toHaveBeenCalled();
  expect(wrapper.findAll('[role="tab"]').map(tab => tab.text())).toEqual(['概况', '库存汇总', '待确认入库']);
  expect(button('仓库配置')).toBeTruthy();
  expect(button('成品入库')).toBeTruthy();
});
