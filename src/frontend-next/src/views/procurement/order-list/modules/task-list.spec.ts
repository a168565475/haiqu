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
    {
      product_name: '折叠椅',
      specification: '50*50*90',
      color_name: '黑',
      material: '铁',
      quantity: '800',
      unit_name: '把'
    },
    {
      product_name: '折叠床',
      specification: '190*60',
      color_name: '蓝',
      material: '铝',
      quantity: '400',
      unit_name: '张'
    }
  ],
  status: 'PENDING',
  progress_percent: 0,
  ordered_offline: false,
  ...changes
});
let wrapper: VueWrapper;
const respond = (...rows: TaskOrderRow[]) =>
  vi.mocked(api.fetchTaskOrders).mockResolvedValue({
    data: rows,
    meta: { page: 1, page_size: 50, total: rows.length, total_pages: 1, open_count: 3 }
  } as never);
async function open(url = '/purchase-orders') {
  const page = await mountListPage(OrderListPage, url, ['purchase-orders', 'purchase-task-order', 'purchase-tracking']);
  wrapper = page.wrapper;
  return { ...page, push: vi.spyOn(page.router, 'push').mockResolvedValue(undefined) };
}
const lastQuery = () => vi.mocked(api.fetchTaskOrders).mock.lastCall![0];
/** 表格还会渲染一份量列宽用的空行，操作按钮要在正文里找 */
async function clickInRow(text: string) {
  const found = wrapper.findAll('tbody button').find(item => item.text() === text);
  await found!.trigger('click');
  await flushPromises();
}
/** 打开这一行的“更多”，点里面的一项 */
async function chooseMore(text: string) {
  await wrapper.get('tbody .row-actions').trigger('click');
  await vi.waitFor(() => expect(document.querySelector('.el-dropdown-menu__item')).toBeTruthy());
  [...document.querySelectorAll<HTMLElement>('.el-dropdown-menu__item')]
    .find(item => item.textContent?.trim() === text)!
    .click();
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
  it('一张表看全部任务单：产品、规格、颜色、材质、订单量、进度和状态各占一列', async () => {
    const { push } = await open();
    expect(lastQuery()).toEqual({ page: 1, page_size: 50 });
    const cells = wrapper
      .findAll('.el-table__body tbody tr')[0]
      .findAll('td')
      .map(cell => cell.text());
    expect(cells.slice(0, 9)).toEqual([
      'RW-2601',
      '折叠椅+1',
      '50*50*90',
      '黑',
      '铁',
      '800 把',
      '2027-01-20',
      '0%',
      '待采购'
    ]);
    expect(wrapper.find('[role="tab"]').exists()).toBe(false);
    await clickInRow('去采购');
    expect(push).toHaveBeenCalledExactlyOnceWith({ name: 'purchase-task-order', params: { taskId: 'task-1' } });
  });

  it('进度只显示进度条和百分比，买完的是已采购', async () => {
    respond(
      row({ status: 'PURCHASING', progress_percent: 40 }),
      row({ production_task_id: 'task-2', status: 'DONE', progress_percent: 100 })
    );
    await open();
    expect(wrapper.findAll('[data-testid="purchase-progress"]').map(item => item.text())).toEqual(['40%', '100%']);
    expect(wrapper.text()).toContain('采购中');
    expect(wrapper.text()).toContain('已采购');
  });

  it('搜索默认查全部状态，按供应商也能找到', async () => {
    await open();
    await wrapper.get('.list-search input').setValue('丙钢管');
    await wrapper.get('.list-search input').trigger('keydown', { key: 'Enter' });
    await flushPromises();
    expect(lastQuery()).toEqual({ search: '丙钢管', page: 1, page_size: 50 });
  });

  it('标题旁边写着还有几张没下完，点一下只看这些', async () => {
    await open();
    expect(wrapper.get('[data-testid="open-count"]').text()).toBe('3 张没下完单');
    await wrapper.get('[data-testid="open-count"]').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ status: 'OPEN' });
  });

  it('标为已采购收在“更多”里，要先确认，标错了可以撤销', async () => {
    const confirm = vi
      .spyOn(ElMessageBox, 'confirm')
      .mockRejectedValueOnce('cancel')
      .mockResolvedValue('confirm' as never);
    await open();
    expect(wrapper.find('tbody').text()).not.toContain('标为已采购');
    await chooseMore('标为已采购');
    expect(api.setTaskOffline).not.toHaveBeenCalled();
    respond(row({ status: 'DONE', progress_percent: 100, ordered_offline: true }));
    await chooseMore('标为已采购');
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(api.setTaskOffline).toHaveBeenLastCalledWith('task-1', true);
    await chooseMore('撤销已采购');
    expect(api.setTaskOffline).toHaveBeenLastCalledWith('task-1', false);
  });

  it('只有查看权限时只能打开看', async () => {
    auth.permissions = new Set(['procurement.view_purchaseorder']);
    await open();
    expect(() => button(wrapper, '去采购')).toThrow();
    expect(wrapper.find('.row-actions').exists()).toBe(false);
    expect(button(wrapper, '查看')).toBeTruthy();
  });
});
