import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/taskOrders';
import { button, mountListPage } from '@/test/list-page';
import type { TaskOrderRow } from '@/types/taskOrder';
import OrderListPage from '../index.vue';

const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  permissions: new Set<string>(),
  hasPermission: (name: string): boolean => auth.permissions.has(name),
  moduleCan: (name: string): boolean => auth.permissions.has(name)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/taskOrders');

const row = (changes: Partial<TaskOrderRow> = {}): TaskOrderRow => ({
  production_task_id: 'task-1',
  task_number: 'RW-2601',
  order_number: 'XS-1',
  delivery_date: '2027-01-20',
  products: [
    { product_name: '折叠椅', color_name: '黑', quantity: '800.0000' },
    { product_name: '折叠椅', color_name: '蓝', quantity: '400.0000' }
  ],
  pending_line_count: 6,
  problem_line_count: 0,
  ordered_supplier_count: 0,
  waiting_suppliers: [],
  bom_confirmed_at: '2026-12-23T08:00:00+08:00',
  is_older: false,
  ordered_offline: false,
  ...changes
});
let wrapper: VueWrapper;
const respond = (...rows: TaskOrderRow[]) =>
  vi.mocked(api.fetchTaskOrders).mockResolvedValue({
    data: rows,
    meta: { page: 1, page_size: 50, total: rows.length, total_pages: 1, tabs: { todo: 3, ordered: 1, done: 2 } }
  } as never);
async function open(url = '/purchase-orders') {
  const page = await mountListPage(OrderListPage, url, ['purchase-orders', 'purchase-task-order', 'purchase-tracking']);
  wrapper = page.wrapper;
  return { ...page, push: vi.spyOn(page.router, 'push').mockResolvedValue(undefined) };
}
const lastQuery = () => vi.mocked(api.fetchTaskOrders).mock.lastCall![0];
async function click(text: string) {
  await button(wrapper, text).trigger('click');
  await flushPromises();
}
/** 表格还会渲染一份量列宽用的空行，操作按钮要在正文里找 */
async function clickInRow(text: string) {
  const found = wrapper.findAll('tbody button').find(item => item.text() === text);
  await found!.trigger('click');
  await flushPromises();
}

beforeEach(() => {
  setActivePinia(createPinia());
  vi.clearAllMocks();
  auth.permissions = new Set([
    'procurement.view_purchaseorder',
    'procurement.add_purchaseorder',
    'procurement.submit_purchaseorder'
  ]);
  respond(row());
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
  document.body.innerHTML = '';
});

describe('采购单列表', () => {
  it('打开就是待下单，一行一张任务单，点“去下单”直接进这张单', async () => {
    const { push } = await open();
    expect(lastQuery()).toEqual({ tab: 'todo', page: 1, page_size: 50 });
    const text = wrapper.text();
    for (const value of ['待下单 3', '已下单 1', '已到齐 2', 'RW-2601', '折叠椅 1,200 · 2 款', '6 行', '还没下过']) {
      expect(text).toContain(value);
    }
    expect(() => button(wrapper, '新建')).toThrow();
    await clickInRow('去下单');
    expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-task-order', params: { taskId: 'task-1' } });
  });

  it('有问题的行另外标出；上线前的要打开开关才查，并注明', async () => {
    respond(row({ problem_line_count: 2, is_older: true, ordered_supplier_count: 3 }));
    await open();
    expect(wrapper.text()).toContain('2 行有问题');
    expect(wrapper.text()).toContain('3 家供应商');
    expect(wrapper.text()).toContain('上线前的');
    await wrapper.get('.el-checkbox input').setValue(true);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ tab: 'todo', older: true });
  });

  it('已下单列出还没到齐的供应商，可以按供应商搜索', async () => {
    await open();
    respond(row({ waiting_suppliers: ['甲五金厂', '丙钢管厂'] }));
    await wrapper.findAll('[role="tab"]')[1].trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ tab: 'ordered' });
    expect(wrapper.text()).toContain('甲五金厂');
    expect(wrapper.find('.el-checkbox').exists()).toBe(false);
    await wrapper.get('.list-search input').setValue('丙钢管');
    await click('查询');
    expect(lastQuery()).toMatchObject({ tab: 'ordered', search: '丙钢管' });
  });

  it('整张不在系统里下单要先确认；在已到齐里可以撤销', async () => {
    const confirm = vi
      .spyOn(ElMessageBox, 'confirm')
      .mockRejectedValueOnce('cancel')
      .mockResolvedValue('confirm' as never);
    await open();
    await clickInRow('这张不在系统里下单');
    expect(api.setTaskOffline).not.toHaveBeenCalled();
    await clickInRow('这张不在系统里下单');
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(api.setTaskOffline).toHaveBeenLastCalledWith('task-1', true);
    respond(row({ ordered_offline: true }));
    await wrapper.findAll('[role="tab"]')[2].trigger('click');
    await flushPromises();
    await clickInRow('撤销');
    expect(api.setTaskOffline).toHaveBeenLastCalledWith('task-1', false);
  });

  it('只有查看权限时只能打开看', async () => {
    auth.permissions = new Set(['procurement.view_purchaseorder']);
    await open();
    expect(() => button(wrapper, '去下单')).toThrow();
    expect(() => button(wrapper, '这张不在系统里下单')).toThrow();
    expect(button(wrapper, '打开')).toBeTruthy();
  });
});
