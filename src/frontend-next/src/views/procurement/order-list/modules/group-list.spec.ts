import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as groupsApi from '@/api/purchaseGroups';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import type { PurchaseGroup } from '@/types/purchaseGroup';
import type { RowAction } from '@/components/list/row-action';
import { groupFixture } from '../test-fixtures';
import OrderListPage from '../index.vue';
import GroupList from './group-list.vue';

const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  permissions: new Set<string>(),
  hasPermission: (name: string): boolean => auth.permissions.has(name),
  moduleCan: (name: string): boolean => auth.permissions.has(name)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/purchaseGroups', () => ({
  fetchPurchaseGroups: vi.fn(),
  fetchPurchaseGroupFilterOptions: vi.fn(),
  fetchVersionedPurchaseGroup: vi.fn(),
  deletePurchaseGroup: vi.fn()
}));
vi.mock('@/api/purchaseOrders', () => ({}));

type Batch = PurchaseGroup['batches'][number];
const draft = { id: 'draft-1', order_number: 'CGDD-1', batch_number: 1, status: 'DRAFT' } as Batch;
const confirmed = {
  ...draft,
  id: 'confirmed-2',
  order_number: 'CGDD-2',
  batch_number: 2,
  status: 'PURCHASING'
} as Batch;

const names = [
  'purchase-orders',
  'packaging-purchases',
  'purchase-group-detail',
  'packaging-purchase-detail',
  'purchase-order-create',
  'packaging-purchase-create'
];
const permissions = {
  view: 'procurement.view_purchaseorder',
  add: 'procurement.add_purchaseorder',
  delete: 'procurement.delete_purchaseorder',
  packaging: 'procurement.manage_packagingpurchase'
};

let wrapper: VueWrapper;
function mockGroups(...groups: PurchaseGroup[]) {
  vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({
    data: groups,
    meta: { total: groups.length, total_pages: 1 }
  } as never);
}
async function open(url = '/purchase-orders') {
  const page = await mountListPage(OrderListPage, url, names);
  wrapper = page.wrapper;
  return { ...page, push: vi.spyOn(page.router, 'push').mockResolvedValue(undefined) };
}
const actions = () => (wrapper.findComponent(RowActions).props() as { actions: Array<RowAction<string>> }).actions;
const action = (key: string) => actions().find(item => item.key === key)!;
async function choose(key: string) {
  wrapper.findComponent(RowActions).vm.$emit('select', key);
  await flushPromises();
}
const cells = () => {
  const headers = wrapper.findAll('thead th').map(cell => cell.text());
  const values = wrapper.findAll('tbody tr:first-child td').map(cell => cell.text());
  return Object.fromEntries(headers.map((header, index) => [header, values[index]]));
};
const apiError = (status: number, message: string) => ({ response: { status, data: { error: { message } } } });

beforeEach(() => {
  setActivePinia(createPinia());
  vi.clearAllMocks();
  auth.permissions = new Set([permissions.view, permissions.add, permissions.delete, permissions.packaging]);
  mockGroups(groupFixture());
  vi.mocked(groupsApi.fetchPurchaseGroupFilterOptions).mockResolvedValue({ production_tasks: [] });
  vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'group-v2' });
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
  document.body.innerHTML = '';
});

describe('采购需求列表：显示', () => {
  it('只显示订单产品，不从材料行猜产品，也不显示客户和销售单', async () => {
    await open();
    expect(cells()).toEqual({
      采购需求单号: 'CGZD-1',
      生产任务单号: 'SC-1',
      产品: '订单产品',
      规格: '180×80',
      颜色: '色卡A / 深蓝 / B12',
      材质: '铝合金',
      订单量: '240 套',
      订单交期: '2026-11-20',
      采购进度: '99.9%0 / 2 项达标',
      批次: '0',
      状态: '采购中',
      操作: '填写采购更多'
    });
    for (const hidden of ['XS-1', '测试客户', '材料行里的产品名', '材料材质', '已并入合并需求']) {
      expect(wrapper.text()).not.toContain(hidden);
    }
  });

  it('手动完成仍显示真实进度与未达标数，不伪造满进度', async () => {
    const group = groupFixture({ display_status: 'COMPLETED', manual_completed_at: '2026-11-02T02:30:00Z' });
    group.progress.lines.forEach(line => Object.assign(line, { progress_percent: '50' }));
    mockGroups(group);
    await open();
    expect(cells()).toMatchObject({ 采购进度: '50%0 / 2 项达标', 状态: '采购完成' });
    expect(wrapper.findComponent({ name: 'ElProgress' }).props('status')).toBe('');
    expect(wrapper.findComponent(StatusTag).props('tone')).toBe('done');
  });

  it('来源待核对时不画进度条', async () => {
    const group = groupFixture();
    group.progress.status = 'UNKNOWN';
    mockGroups(group);
    await open();
    expect(wrapper.get('[data-testid="purchase-group-total-progress"]').text()).toBe('待核对');
    expect(wrapper.findComponent({ name: 'ElProgress' }).exists()).toBe(false);
  });

  it.each([null, undefined])('产品来源缺失（%s）时占位', async product => {
    mockGroups(groupFixture({ product, order_delivery_date: null }));
    await open();
    expect(cells()).toMatchObject({
      产品: '来源待核对',
      规格: '—',
      颜色: '—',
      材质: '—',
      订单量: '—',
      订单交期: '—'
    });
  });

  it('多款产品只显示第一款和其余款数，悬停列出每款及订单量', async () => {
    const { product } = groupFixture();
    const second = { product_name: '沙滩椅', specification: '60×70', material: '钢管', order_quantity: '120' };
    const noColor = { color_card: '', color_name: '', color_code: '' };
    mockGroups(groupFixture({ products: [product!, { ...product!, ...second, ...noColor }] }));
    await open();
    expect(cells()).toMatchObject({ 产品: '订单产品+1', 规格: '180×80', 订单量: '240 套' });
    await wrapper.get('[data-product-cell]').trigger('mouseenter');
    await vi.waitFor(() => expect(document.querySelector('.product-details-popper table')).not.toBeNull());
    const table = document.querySelector('.product-details-popper table')!;
    const rows = Array.from(table.querySelectorAll('tr'), row => Array.from(row.children, cell => cell.textContent));
    expect(rows).toEqual([
      ['产品', '规格', '颜色', '材质', '订单量'],
      ['订单产品', '180×80', '色卡A / 深蓝 / B12', '铝合金', '240 套'],
      ['沙滩椅', '60×70', '—', '钢管', '120 套']
    ]);
  });

  it('同批两张采购单只算一批', async () => {
    mockGroups(groupFixture({ batches: [draft, confirmed, { ...confirmed, id: 'other' }] }));
    await open();
    expect(cells().批次).toBe('2');
  });

  it('没有数据时说明暂无采购需求', async () => {
    mockGroups();
    await open();
    expect(wrapper.text()).toContain('暂无采购需求');
  });
});

describe('采购需求列表：查询', () => {
  it('只发送任务和分页；加载失败不保留旧结果，可以重新加载', async () => {
    await open();
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenLastCalledWith({ page: 1, page_size: 50 });
    const select = wrapper.findComponent({ name: 'ElSelect' });
    select.vm.$emit('update:modelValue', 'task-2');
    select.vm.$emit('change', 'task-2');
    await flushPromises();
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenLastCalledWith({
      production_task_id: 'task-2',
      page: 1,
      page_size: 50
    });
    vi.mocked(groupsApi.fetchPurchaseGroups).mockRejectedValueOnce(new Error('网络异常'));
    await button(wrapper, '刷新').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('采购需求加载失败，请重试。');
    expect(wrapper.text()).not.toContain('CGZD-1');
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('CGZD-1');
  });

  it('筛选包含不在当前页的任务；选项失败时提示并可重试', async () => {
    const tasks = [{ id: 'empty-task', task_number: 'EMPTY', order_number: 'SAVED' }];
    vi.mocked(groupsApi.fetchPurchaseGroupFilterOptions)
      .mockRejectedValueOnce(new Error('失败'))
      .mockResolvedValueOnce({ production_tasks: tasks });
    await open();
    expect(wrapper.text()).toContain('生产订单筛选选项加载失败。');
    await button(wrapper, '重试选项').trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('生产订单筛选选项加载失败。');
    await wrapper.get('.list-filters .el-select__wrapper').trigger('click');
    await vi.waitFor(() =>
      expect(document.querySelector('.el-select-dropdown')?.textContent).toContain('EMPTY · SAVED')
    );
  });

  it('包材采购所有请求都走包材接口', async () => {
    await open('/packaging-purchases');
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledWith({ page: 1, page_size: 50 }, true);
    expect(groupsApi.fetchPurchaseGroupFilterOptions).toHaveBeenCalledWith(true);
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    await choose('remove');
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledWith('group-1', undefined, true);
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledWith('group-1', 'group-v2', true);
  });
});

describe('采购需求列表：操作', () => {
  it.each([
    ['/purchase-orders', { name: 'purchase-batch-create', params: { groupId: 'group-1' } }],
    ['/packaging-purchases', { name: 'packaging-purchase-batch', query: { group_ids: ['group-1'] } }]
  ])('有新增权限时可填写第一批采购：%s', async (url, target) => {
    const { push } = await open(url);
    await choose('fill');
    expect(push).toHaveBeenCalledExactlyOnceWith(target);
  });

  it('只有查看权限时不能填写和删除', async () => {
    auth.permissions = new Set([permissions.view]);
    await open();
    expect(rowActionKeys(wrapper)).toEqual(['view', 'sheets']);
  });

  it('已有批次后不再填写第一批；可查看需求和采购表格', async () => {
    mockGroups(groupFixture({ batches: [draft, confirmed] }));
    const { push } = await open();
    expect(rowActionKeys(wrapper)).toEqual(['view', 'sheets', 'remove']);
    await choose('view');
    expect(push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } });
    await choose('sheets');
    expect(push).toHaveBeenLastCalledWith({
      name: 'supplier-purchase-sheets',
      query: { purchase_group_id: 'group-1' }
    });
  });

  it('包材需求的查看和采购表格进入包材页面', async () => {
    mockGroups(groupFixture({ batches: [confirmed] }));
    const { push } = await open('/packaging-purchases');
    await choose('view');
    expect(push).toHaveBeenLastCalledWith({ name: 'packaging-purchase-detail', params: { id: 'group-1' } });
    await choose('sheets');
    expect(push).toHaveBeenLastCalledWith({
      name: 'supplier-purchase-sheets',
      query: { purchase_group_id: 'group-1', purchase_scope: 'PACKAGING' }
    });
  });

  it('草稿没有采购表；不能删除时说明原因；没有删除权限时不显示删除', async () => {
    const reason = '本需求已并入合并采购，需保留原单据供追溯。';
    mockGroups(
      groupFixture({
        batches: [draft],
        combined_into_group_id: 'group-9',
        deletion: { can_delete: false, blocked_reason: reason }
      })
    );
    await open();
    expect(wrapper.text()).toContain('已并入合并需求');
    expect(action('sheets')).toMatchObject({ disabled: true, title: '确认采购批次后可查看采购表格' });
    expect(action('remove')).toMatchObject({ disabled: true, title: reason });
    await choose('remove');
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled();
    wrapper.unmount();
    auth.permissions.delete(permissions.delete);
    await open();
    expect(rowActionKeys(wrapper)).toEqual(['view', 'sheets']);
  });

  it('取消不删除；确认用最新版本提交并刷新当前列表', async () => {
    const confirm = vi
      .spyOn(ElMessageBox, 'confirm')
      .mockRejectedValueOnce('cancel')
      .mockResolvedValueOnce('confirm' as never);
    await open();
    await choose('remove');
    expect(groupsApi.deletePurchaseGroup).not.toHaveBeenCalled();
    await choose('remove');
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(groupsApi.deletePurchaseGroup).toHaveBeenCalledExactlyOnceWith('group-1', 'group-v2');
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledTimes(2);
  });

  it('最后一页只剩一条时，删除后退到上一页', async () => {
    vi.mocked(groupsApi.fetchPurchaseGroups).mockResolvedValue({
      data: [groupFixture()],
      meta: { total: 51, total_pages: 2 }
    } as never);
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    await open('/purchase-orders?page=2');
    await choose('remove');
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenLastCalledWith({ page: 1, page_size: 50 });
  });

  it('确认期间列表重新查询过，放弃这次删除', async () => {
    let confirmDeletion!: (value: never) => void;
    vi.spyOn(ElMessageBox, 'confirm').mockReturnValue(
      new Promise(resolve => {
        confirmDeletion = resolve;
      })
    );
    await open();
    await choose('remove');
    await button(wrapper, '刷新').trigger('click');
    confirmDeletion('confirm' as never);
    await flushPromises();
    expect(groupsApi.deletePurchaseGroup).not.toHaveBeenCalled();
  });

  it.each([
    [412, 2],
    [500, 1]
  ])('删除失败 %s 时保留原因，版本过期才刷新列表', async (status, loads) => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    vi.mocked(groupsApi.deletePurchaseGroup).mockRejectedValueOnce(apiError(status, '采购需求已变化。'));
    await open();
    await choose('remove');
    expect(wrapper.text()).toContain('采购需求已变化。');
    expect(groupsApi.fetchPurchaseGroups).toHaveBeenCalledTimes(loads);
  });
});

describe('采购需求和包材采购的入口', () => {
  it('采购需求：有采购跟踪，没有包材退货', async () => {
    auth.permissions = new Set([permissions.view]);
    const { push } = await open();
    expect(wrapper.get('h1').text()).toBe('采购需求');
    expect(() => button(wrapper, '新建')).toThrow();
    expect(() => button(wrapper, '包材退货')).toThrow();
    await button(wrapper, '采购跟踪').trigger('click');
    expect(push).toHaveBeenLastCalledWith({ name: 'purchase-tracking' });
  });

  it('包材采购只看包材权限，忽略 view=orders', async () => {
    auth.permissions = new Set([permissions.packaging]);
    const { push } = await open('/packaging-purchases?view=orders');
    expect(wrapper.findComponent(GroupList).props()).toMatchObject({
      canAdd: true,
      canDelete: true,
      packaging: true
    });
    expect(wrapper.get('h1').text()).toBe('包材采购');
    await button(wrapper, '包材退货').trigger('click');
    expect(push).toHaveBeenLastCalledWith({
      name: 'purchase-return-records',
      query: { purchase_scope: 'PACKAGING', from: 'orders' }
    });
    await button(wrapper, '新建包材采购').trigger('click');
    expect(push).toHaveBeenLastCalledWith({ name: 'packaging-purchase-create' });
  });

  it('只有普通采购权限不能看包材采购', async () => {
    auth.permissions = new Set([permissions.view]);
    await open('/packaging-purchases');
    expect(wrapper.text()).toContain('无权查看采购订单');
    expect(groupsApi.fetchPurchaseGroups).not.toHaveBeenCalled();
  });
});

it('还没下单的任务不在列表里，顶上提示几张，点开单独列出；包材采购不提示', async () => {
  useMenuTodoStore().counts = { 'purchase-orders': 22 };
  await open('/packaging-purchases');
  expect(wrapper.find('.todo-notice').exists()).toBe(false);
  wrapper.unmount();
  await open();
  expect(wrapper.get('.todo-notice').text()).toContain('22 张任务的 BOM 已确认，还没下单');
});
