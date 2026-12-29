import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElPagination, ElSelect } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import ReceiptBatchColors from '../ReceiptBatchColors.vue';
import OutboundList from './index.vue';

const api = vi.hoisted(() => ({ list: vi.fn(), options: vi.fn() }));
vi.mock('@/api/inventory', () => ({
  fetchFinishedGoodsOutbounds: api.list,
  fetchFinishedGoodsFilterOptions: api.options
}));

const fixture = () => ({
  total: 1,
  items: [
    {
      id: 'out-1',
      outbound_number: 'CK-001',
      shipment_date: '2026-10-21',
      responsible_employee_name: '负责人',
      loading_fee: '12.50',
      other_fee: '2.00',
      lines: [
        {
          id: 'line-1',
          task_number_snapshot: 'HT-001',
          receipt_number: 'CPRK-001',
          product_code_snapshot: 'CODE-A',
          product_name_snapshot: '产品A',
          specification_snapshot: '10×20',
          actual_color: '红',
          order_quantity: 2000 as number | null,
          received_quantity: 800,
          outbound_quantity: 300,
          unit_name: '箱',
          warehouse_name: '成品仓A'
        },
        {
          id: 'line-2',
          task_number_snapshot: 'HT-002',
          product_code_snapshot: 'CODE-B',
          product_name_snapshot: '产品B',
          specification_snapshot: '20×30',
          actual_color: '蓝',
          order_quantity: 1500 as number | null,
          received_quantity: 600,
          outbound_quantity: 200,
          unit_name: '个',
          warehouse_name: '成品仓B'
        }
      ]
    }
  ]
});

let wrapper: VueWrapper;
let router: Router;
async function render(query: Record<string, string> = { product_line_id: 'task-line' }) {
  const page = { template: '<div />' };
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/outbounds', component: page },
      { path: '/outbounds/:outboundId', name: 'finished-goods-outbound-detail', component: page }
    ]
  });
  await router.push({ path: '/outbounds', query });
  vi.spyOn(router, 'push').mockResolvedValue(undefined);
  wrapper = mount(OutboundList, { global: { plugins: [ElementPlus, router] } });
  await flushPromises();
}
const rows = () => wrapper.findAll('tbody tr');
const headings = () => wrapper.findAll('thead th').map(cell => cell.text());
/** 首行没有被合并掉的格子，按列名取 */
const firstRowCell = (name: string) => rows()[0].findAll('td')[headings().indexOf(name)];
async function submitFilters() {
  await wrapper.get('form').trigger('submit');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  api.list.mockResolvedValue(fixture());
  api.options.mockResolvedValue({
    warehouses: [{ id: 'warehouse-a', warehouse_name: '成品仓A' }],
    zones: []
  });
});
afterEach(() => wrapper?.unmount());

it('同一任务多色只列一张出货单，同款跨库位按原款计订单量，分批计入库和出库', async () => {
  const data = fixture();
  const { lines } = data.items[0];
  Object.assign(lines[0], { production_task_product_id: 'p1', receipt_id: 'r1', location_number: 'A1' });
  Object.assign(lines[1], {
    task_number_snapshot: 'HT-001',
    unit_name: '箱',
    production_task_product_id: 'p2',
    receipt_number: 'CPRK-002',
    receipt_id: 'r2',
    location_number: 'A2'
  });
  lines.push({
    ...lines[0],
    id: 'line-3',
    ...{ receipt_id: 'r3', receipt_number: 'CPRK-003', location_number: 'A3' },
    received_quantity: 100,
    outbound_quantity: 60
  });
  api.list.mockResolvedValue(data);
  await render();
  expect(rows()).toHaveLength(1);
  expect(firstRowCell('颜色').text()).toContain('+1');
  expect(firstRowCell('来源入库批次').text()).toBe('CPRK-001、CPRK-002、CPRK-003');
  expect(firstRowCell('订单数量').text()).toBe('3,500 箱');
  expect(firstRowCell('入库数量').text()).toBe('1,500 箱');
  expect(firstRowCell('出库数量').text()).toBe('560 箱');
  expect(firstRowCell('出库仓库 / 库位').text()).toContain('A1、A2、A3');
  expect(firstRowCell('装卸费用').text()).toBe('12.5');
  expect(wrapper.getComponent(ReceiptBatchColors).props('products')).toMatchObject([
    { color: '红', quantity: '360 箱' },
    { color: '蓝', quantity: '200 箱' }
  ]);
});

it('同一任务的不同单位各算各的，不把箱和个相加', async () => {
  const data = fixture();
  data.items[0].lines[1].task_number_snapshot = 'HT-001';
  api.list.mockResolvedValue(data);
  await render();
  expect(rows()).toHaveLength(1);
  expect(firstRowCell('出库数量').text()).toBe('300 箱、200 个');
});

it('同单不同任务逐行保留各自数量、单位和仓库，整单费用及分页不重复', async () => {
  await render();
  expect(wrapper.get('h1').text()).toBe('成品出库记录');
  expect(headings().slice(0, 2)).toEqual(['任务单号 / 原单号', '出货单号']);
  expect(rows()).toHaveLength(2);
  const [first, second] = rows();
  for (const value of ['HT-001', 'CODE-A', '产品A', '10×20', '红', '2,000 箱', '800 箱', '300 箱', '成品仓A']) {
    expect(first.text()).toContain(value);
  }
  for (const value of ['HT-002', 'CODE-B', '产品B', '20×30', '蓝', '1,500 个', '600 个', '200 个', '成品仓B']) {
    expect(second.text()).toContain(value);
  }
  expect(wrapper.findAll('tbody td').filter(cell => cell.text() === '12.5')).toHaveLength(1);
  // 出货单号、日期负责人、两项费用、操作共用一格
  expect(first.findAll('td[rowspan="2"]')).toHaveLength(5);
  expect(second.text()).not.toContain('CK-001');
  expect(second.find('button').exists()).toBe(false);
  expect(wrapper.text()).toContain('共 1 条');
});

it('打开出货单时带上当前筛选和产品范围', async () => {
  await render({ product_line_id: 'task-line', q: 'CODE-A' });
  await wrapper
    .findAll('button')
    .find(button => button.text() === '查看出货单')!
    .trigger('click');
  expect(router.push).toHaveBeenCalledExactlyOnceWith({
    name: 'finished-goods-outbound-detail',
    params: { outboundId: 'out-1' },
    query: { product_line_id: 'task-line', q: 'CODE-A', warehouse_id: undefined }
  });
});

it('查询与重置向服务端传递筛选，翻页使用已查询的条件并保留产品范围', async () => {
  api.list.mockResolvedValue({ ...fixture(), total: 150 });
  await render();
  const input = wrapper.get('form input');
  await input.setValue(' CODE-A ');
  wrapper.getComponent(ElSelect).vm.$emit('update:modelValue', 'warehouse-a');
  await submitFilters();
  expect(api.list).toHaveBeenLastCalledWith(
    expect.objectContaining({ q: 'CODE-A', warehouse_id: 'warehouse-a', product_line_id: 'task-line', page: 1 })
  );
  await input.setValue('未应用的关键词');
  wrapper.getComponent(ElPagination).vm.$emit('update:current-page', 2);
  await flushPromises();
  expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'CODE-A', page: 2 }));
  await wrapper
    .findAll('button')
    .find(button => button.text() === '重置')!
    .trigger('click');
  await flushPromises();
  expect(api.list).toHaveBeenLastCalledWith(
    expect.objectContaining({ q: undefined, warehouse_id: undefined, page: 1, product_line_id: 'task-line' })
  );
});

it('查看全部只去掉来源限制，换任务时按新范围从第一页读取', async () => {
  await render({ production_task_id: 'task-1', q: 'CODE' });
  await wrapper
    .findAll('button')
    .find(button => button.text() === '查看全部')!
    .trigger('click');
  await flushPromises();
  expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ production_task_id: undefined, q: 'CODE' }));
  await router.replace({ query: { production_task_id: 'task-2' } });
  await flushPromises();
  expect(api.list).toHaveBeenLastCalledWith(
    expect.objectContaining({ production_task_id: 'task-2', q: undefined, page: 1 })
  );
  expect(api.list).toHaveBeenCalledTimes(3);
});

it('失败后清除旧明细；来源数量缺失显示未知，真实零值保留', async () => {
  const data = fixture();
  Object.assign(data.items[0].lines[0], { order_quantity: null, received_quantity: 0 });
  api.list.mockResolvedValue(data);
  await render();
  expect(firstRowCell('订单数量').text()).toBe('—');
  expect(firstRowCell('入库数量').text()).toBe('0 箱');
  expect(firstRowCell('出库数量').text()).toBe('300 箱');
  api.list.mockRejectedValueOnce(new Error('unavailable'));
  await submitFilters();
  expect(wrapper.text()).toContain('出库记录读取失败');
  expect(wrapper.text()).not.toContain('CODE-A');
});

it('没有明细的单据仍列出单号和费用', async () => {
  const data = fixture();
  data.items[0].lines = [];
  api.list.mockResolvedValue(data);
  await render();
  expect(rows()).toHaveLength(1);
  expect(rows()[0].text()).toContain('CK-001');
  expect(firstRowCell('出库数量').text()).toBe('—');
});
