import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPurchaseGroups } from '@/api/purchaseGroups';
import * as api from '@/api/purchaseOrders';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import OrderListPage from '../index.vue';

const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  permissions: new Set<string>(),
  hasPermission: (name: string): boolean => auth.permissions.has(name),
  moduleCan: (name: string): boolean => auth.permissions.has(name)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/purchaseOrders', () => ({
  fetchPurchaseOrders: vi.fn(),
  fetchPurchaseOrderFilterOptions: vi.fn(),
  fetchVersionedPurchaseOrder: vi.fn(),
  deletePurchaseOrder: vi.fn(),
  completePurchaseOrder: vi.fn()
}));
vi.mock('@/api/purchaseGroups', () => ({
  fetchPurchaseGroups: vi.fn(async () => ({ data: [], meta: { total: 0, total_pages: 0 } })),
  fetchPurchaseGroupFilterOptions: vi.fn(async () => ({ production_tasks: [] }))
}));
vi.mock('@/components/procurement/PurchaseOrderCompleteDialog.vue', () => ({
  default: {
    name: 'CompleteDialog',
    props: ['visible', 'record', 'submitting'],
    emits: ['cancel', 'confirm'],
    render: () => null
  }
}));

const all = {
  view: 'procurement.view_purchaseorder',
  add: 'procurement.add_purchaseorder',
  change: 'procurement.change_purchaseorder',
  submit: 'procurement.submit_purchaseorder',
  delete: 'procurement.delete_purchaseorder',
  complete: 'access_control.complete_purchaseorder'
};
const completion = {
  can_complete: true,
  blocked_reason: '',
  inbound_status: 'PENDING_RECEIPT',
  inbound_status_display: '等待入库',
  has_returns: false,
  return_status: 'NONE'
};
const order = {
  id: 'order-1',
  order_number: 'CGDD2026091701',
  purchase_group_id: null as string | null,
  source_type: 'PRODUCTION',
  production_task_number: 'HT26001',
  delivery_date: '2026-09-30',
  product_summary: [] as unknown[],
  line_count: 3,
  supplier_assigned_line_count: 1,
  supplier_count: 1,
  supplier_summary: [],
  currency_code: 'CNY',
  total_amount: '1234.5650' as string | null,
  status: 'PURCHASING',
  status_display: '采购中',
  created_at: '2026-09-17T00:00:00Z',
  completion
};

let wrapper: VueWrapper;
async function open(row: Partial<typeof order> = {}, url = '/purchase-orders?view=orders') {
  vi.mocked(api.fetchPurchaseOrders).mockResolvedValue({
    data: [{ ...order, ...row }],
    meta: { total: 100, total_pages: 2 }
  } as never);
  const page = await mountListPage(OrderListPage, url, ['purchase-orders', 'purchase-order-detail']);
  wrapper = page.wrapper;
  return page;
}
const lastQuery = () => vi.mocked(api.fetchPurchaseOrders).mock.lastCall![0];
async function select(label: string, value: string) {
  const control = wrapper
    .findAllComponents({ name: 'ElSelect' })
    .find(item => item.props('ariaLabel') === label || item.attributes('aria-label') === label)!;
  control.vm.$emit('update:modelValue', value);
  control.vm.$emit('change', value);
  await flushPromises();
}
async function choose(key: string) {
  wrapper.findComponent(RowActions).vm.$emit('select', key);
  await flushPromises();
}
const dialog = () => wrapper.findComponent({ name: 'CompleteDialog' });
const apiError = (status: number, message = '') => ({ response: { status, data: { error: { message } } } });

beforeEach(() => {
  setActivePinia(createPinia());
  vi.clearAllMocks();
  auth.permissions = new Set(Object.values(all));
  vi.mocked(api.fetchPurchaseOrderFilterOptions).mockResolvedValue({
    production_tasks: [],
    suppliers: [],
    statuses: []
  });
  vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue({ data: order, etag: 'v1' } as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
  document.body.innerHTML = '';
});

describe('采购订单视图：切换与权限', () => {
  it('默认显示采购需求，?view=orders 才列出采购订单；切换后不带走页码', async () => {
    const { router } = await open({}, '/purchase-orders');
    expect(wrapper.get('h1').text()).toBe('采购需求');
    expect(api.fetchPurchaseOrders).not.toHaveBeenCalled();
    await router.push('/purchase-orders?view=orders&page=2');
    await flushPromises();
    expect(wrapper.get('h1').text()).toBe('采购订单');
    expect(lastQuery()).toMatchObject({ page: 2 });
    vi.mocked(fetchPurchaseGroups).mockClear();
    await router.push('/purchase-orders');
    await flushPromises();
    expect(wrapper.get('h1').text()).toBe('采购需求');
    expect(fetchPurchaseGroups).toHaveBeenCalledExactlyOnceWith({ page: 1, page_size: 50 });
    expect(router.currentRoute.value.fullPath).toBe('/purchase-orders');
  });

  it.each([
    ['仅供应商权限', ['procurement.view_supplier'], false, false],
    ['仅采购查看权限', [all.view], false, true],
    ['无查看权限', [], false, false],
    ['管理员', [], true, true]
  ])('%s：请求遵循权限', async (_name, permissions, superuser, allowed) => {
    auth.permissions = new Set(permissions);
    auth.user.is_superuser = superuser;
    await open();
    auth.user.is_superuser = false;
    expect(wrapper.text().includes('无权查看采购订单')).toBe(!allowed);
    expect(api.fetchPurchaseOrders).toHaveBeenCalledTimes(allowed ? 1 : 0);
    expect(api.fetchPurchaseOrderFilterOptions).toHaveBeenCalledTimes(allowed ? 1 : 0);
  });
});

describe('采购订单视图：显示', () => {
  it('来源、交期、金额、供应商进度和入库情况', async () => {
    await open();
    const text = wrapper.get('tbody tr').text();
    for (const value of ['CGDD2026091701', 'HT26001', '生产订单', '2026-09-30', 'CNY 1,234.57', '1/3 行 · 1家']) {
      expect(text).toContain(value);
    }
    expect(wrapper.get('[data-testid="purchase-inbound-status"]').text()).toBe('等待入库');
    expect(wrapper.text()).not.toContain('退货情况');
  });

  it('打样单显示样品采购需求；没有币种或金额时待计算', async () => {
    await open({ source_type: 'SAMPLE', source_number: 'DY-1', total_amount: null } as never);
    const text = wrapper.get('tbody tr').text();
    for (const value of ['DY-1', '打样单', '样品采购需求 3项', '待计算']) expect(text).toContain(value);
  });

  it('只显示首款产品，悬停展开其余各款', async () => {
    const chair = {
      product_name: '折叠椅',
      specification: '60cm',
      material: '钢',
      color_name: '白色',
      color_card: '/',
      color_code: ''
    };
    const bed = { ...chair, product_name: '折叠床', specification: '90cm', color_name: '' };
    await open({ product_summary: [chair, bed] });
    const cell = wrapper.get('[data-product-cell]');
    expect(cell.text()).toBe('折叠椅+1');
    expect(wrapper.get('.el-table__body').text()).not.toContain('90cm');
    await cell.trigger('mouseenter');
    await vi.waitFor(() => expect(document.querySelector('.product-details-popper table')).not.toBeNull());
    const table = document.querySelector('.product-details-popper table')!;
    expect(Array.from(table.querySelectorAll('tr'), row => Array.from(row.children, item => item.textContent))).toEqual(
      [
        ['产品', '规格', '颜色', '材质'],
        ['折叠椅', '60cm', '白色', '钢'],
        ['折叠床', '90cm', '—', '钢']
      ]
    );
  });

  it('完成备注在采购状态上悬停可见', async () => {
    await open({ status: 'COMPLETED', status_display: '已完成采购', completion_remark: '尾数不再补' } as never);
    expect(wrapper.findComponent(StatusTag).attributes('title')).toBe('尾数不再补');
  });
});

describe('采购订单视图：查询', () => {
  it('首次查询的参数与旧页一致', async () => {
    await open();
    expect(lastQuery()).toEqual({
      page: 1,
      page_size: 50,
      q: undefined,
      production_task_id: undefined,
      supplier_id: undefined,
      status: '',
      return_status: '',
      created_after: undefined,
      ordering: '-updated_at'
    });
  });

  it('搜索支持回车和清空，返回第一页并保留采购状态；输入法选词不触发', async () => {
    await open();
    await select('采购状态筛选', 'SUBMITTED');
    wrapper.findComponent({ name: 'ElPagination' }).vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ page: 2, status: 'SUBMITTED' });
    vi.mocked(api.fetchPurchaseOrders).mockClear();
    const input = wrapper.get('.list-search input');
    await input.setValue('  CGDD001  ');
    await input.trigger('keydown', { key: 'Enter', isComposing: true });
    expect(api.fetchPurchaseOrders).not.toHaveBeenCalled();
    await input.trigger('keydown', { key: 'Enter' });
    await flushPromises();
    expect(api.fetchPurchaseOrders).toHaveBeenCalledTimes(1);
    expect(lastQuery()).toMatchObject({ q: 'CGDD001', page: 1, status: 'SUBMITTED' });
    await wrapper.get('.list-search').trigger('mouseenter');
    await wrapper.get('.list-search .el-input__clear').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ q: undefined, page: 1, status: 'SUBMITTED' });
  });

  it('采购状态和退货状态选中即查询，清空恢复', async () => {
    const { router } = await open();
    const push = vi.spyOn(router, 'push');
    await select('采购状态筛选', 'COMPLETED');
    expect(lastQuery()).toMatchObject({ status: 'COMPLETED' });
    await select('采购状态筛选', '');
    expect(lastQuery()).toMatchObject({ status: '' });
    await select('退货状态筛选', 'QUALITY_GENERATED');
    expect(lastQuery()).toMatchObject({ return_status: 'QUALITY_GENERATED' });
    expect(push).not.toHaveBeenCalled();
  });

  it('筛选选项慢或失败都不影响列表，搜索只刷新列表', async () => {
    vi.mocked(api.fetchPurchaseOrderFilterOptions).mockRejectedValueOnce(apiError(500));
    await open();
    expect(wrapper.text()).toContain('采购订单筛选项加载失败，请稍后重试。');
    expect(wrapper.text()).toContain('CGDD2026091701');
    await button(wrapper, '查询').trigger('submit');
    await flushPromises();
    expect(api.fetchPurchaseOrders).toHaveBeenCalledTimes(2);
    expect(api.fetchPurchaseOrderFilterOptions).toHaveBeenCalledTimes(1);
  });

  it('没有权限时用固定提示，其他错误先显示具体字段原因', async () => {
    vi.mocked(api.fetchPurchaseOrderFilterOptions)
      .mockRejectedValueOnce(apiError(403, '后端说明'))
      .mockRejectedValueOnce({
        response: { status: 400, data: { error: { message: '参数错误', field_errors: { q: ['关键字过长'] } } } }
      });
    await open();
    expect(wrapper.text()).toContain('当前账号没有查看采购订单的权限。');
    await button(wrapper, '重试选项').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('关键字过长');
  });
});

describe('采购订单视图：操作', () => {
  it.each([
    ['草稿', { status: 'DRAFT' }, ['details', 'confirm', 'delete']],
    ['已确认', { status: 'SUBMITTED' }, ['details', 'confirm', 'sheets', 'complete', 'delete']],
    ['采购中', {}, ['details', 'sheets', 'complete', 'delete']],
    ['已完成', { status: 'COMPLETED' }, ['details', 'sheets']],
    [
      '有退货',
      { completion: { ...completion, return_status: 'PROCUREMENT_CONFIRMED' } },
      ['details', 'returns', 'sheets', 'complete', 'delete']
    ]
  ])('按状态显示：%s', async (_name, row, expected) => {
    await open(row);
    expect(rowActionKeys(wrapper)).toEqual(expected);
  });

  it('只有查看权限时只能看明细和采购表', async () => {
    auth.permissions = new Set([all.view]);
    await open({ status: 'SUBMITTED' });
    expect(rowActionKeys(wrapper)).toEqual(['details', 'sheets']);
    expect(() => button(wrapper, '新建采购订单')).toThrow();
  });

  it('确认草稿要同时有新增和提交权限', async () => {
    auth.permissions.delete(all.submit);
    await open({ status: 'DRAFT' });
    expect(rowActionKeys(wrapper)).not.toContain('confirm');
  });

  it('不能完成时禁用并说明原因', async () => {
    await open({ completion: { ...completion, can_complete: false, blocked_reason: '等待入库' } });
    const { actions } = wrapper.findComponent(RowActions).props() as { actions: RowAction[] };
    expect(actions).toContainEqual({ key: 'complete', label: '完成采购', disabled: true, title: '等待入库' });
  });

  it('完成采购：用打开弹窗时的版本提交，版本过期时关闭弹窗并刷新', async () => {
    await open();
    await choose('complete');
    expect(dialog().props()).toMatchObject({ visible: true, record: order });
    vi.mocked(api.completePurchaseOrder).mockRejectedValueOnce(apiError(412, '单据已更新。'));
    const message = vi.spyOn(ElMessage, 'error');
    dialog().vm.$emit('confirm', '不需要的备注');
    await flushPromises();
    expect(api.completePurchaseOrder).toHaveBeenCalledWith('order-1', '', 'v1');
    expect(message).toHaveBeenCalledWith('单据已更新。');
    expect(dialog().props('visible')).toBe(false);
    expect(api.fetchPurchaseOrders).toHaveBeenCalledTimes(2);
  });

  it('有退货的采购单必须带备注；其他错误保留弹窗', async () => {
    const data = { ...order, completion: { ...completion, has_returns: true } };
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue({ data, etag: 'v3' } as never);
    vi.mocked(api.completePurchaseOrder).mockRejectedValueOnce(apiError(500));
    await open();
    await choose('complete');
    dialog().vm.$emit('confirm', '  ');
    await flushPromises();
    expect(api.completePurchaseOrder).not.toHaveBeenCalled();
    dialog().vm.$emit('confirm', ' 退货已补齐 ');
    await flushPromises();
    expect(api.completePurchaseOrder).toHaveBeenCalledWith('order-1', '退货已补齐', 'v3');
    expect(dialog().props('visible')).toBe(true);
  });

  it.each([
    ['最新状态不能完成', { data: { ...order, status: 'COMPLETED' }, etag: 'v2' }],
    ['没有版本号', { data: order, etag: '' }]
  ])('%s时不打开弹窗', async (_name, latest) => {
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValueOnce(latest as never);
    await open();
    await choose('complete');
    expect(dialog().props('visible')).toBe(false);
  });

  it('删除：批次先读最新版本，单独的采购订单直接删除', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    await open({ purchase_group_id: 'group-1' });
    await choose('delete');
    expect(confirm.mock.lastCall![0]).toContain('确定删除采购批次');
    expect(api.deletePurchaseOrder).toHaveBeenLastCalledWith('order-1', 'v1');
    wrapper.unmount();
    vi.mocked(api.fetchVersionedPurchaseOrder).mockClear();
    await open();
    await choose('delete');
    expect(confirm.mock.lastCall![0]).toContain('确定删除采购订单');
    expect(api.fetchVersionedPurchaseOrder).not.toHaveBeenCalled();
    expect(api.deletePurchaseOrder).toHaveBeenLastCalledWith('order-1', undefined);
  });

  it('批次取不到版本号时不删除', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValueOnce({ data: order, etag: '' } as never);
    await open({ purchase_group_id: 'group-1' });
    await choose('delete');
    expect(api.deletePurchaseOrder).not.toHaveBeenCalled();
  });
});
