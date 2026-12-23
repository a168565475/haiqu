import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/purchaseOrders';
import type { RowAction } from '@/components/list/row-action';
import RowActions from '@/components/list/row-actions.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';
import SheetList from './index.vue';

const generate = 'access_control.generate_purchasesheets';
const publish = 'procurement.publish_supplierpurchasesheet';
const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  permissions: new Set<string>(),
  hasPermission: (name: string): boolean => auth.permissions.has(name),
  moduleCan: (name: string): boolean => auth.permissions.has(name)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/purchaseOrders', () => ({
  fetchSupplierPurchaseSheets: vi.fn(),
  batchDownloadSupplierPurchaseSheets: vi.fn(),
  batchPublishSupplierPurchaseSheets: vi.fn(),
  downloadSupplierPurchaseSheetXlsx: vi.fn(),
  ensureDefaultPurchaseSheets: vi.fn()
}));
const downloadBlob = vi.hoisted(() => vi.fn());
vi.mock('@/utils/download', () => ({ downloadBlob }));

const base = { version_number: 1, updated_at: '2026-10-26T00:00:00Z', supplier_name_snapshot: '供应商甲' };
const draft = {
  ...base,
  id: 'draft',
  sheet_number: 'CGDD-1',
  status: 'DRAFT',
  status_display: '草稿',
  total_amount: '10'
} as SupplierPurchaseSheet;
const published = {
  ...base,
  id: 'published',
  sheet_number: 'CGDD-2',
  status: 'PUBLISHED',
  status_display: '已发布',
  total_amount: '20'
} as SupplierPurchaseSheet;

let wrapper: VueWrapper;
function mockSheets(...sheets: SupplierPurchaseSheet[]) {
  vi.mocked(api.fetchSupplierPurchaseSheets).mockResolvedValue({
    data: sheets,
    meta: { total: 120, total_pages: 3 }
  } as never);
}
async function open(url = '/list') {
  const page = await mountListPage(SheetList, url, ['supplier-purchase-sheet-editor', 'purchase-contract-templates']);
  wrapper = page.wrapper;
  return page;
}
const lastQuery = () => vi.mocked(api.fetchSupplierPurchaseSheets).mock.lastCall![0];
async function select(sheets: SupplierPurchaseSheet[]) {
  wrapper.findComponent({ name: 'ElTable' }).vm.$emit('selection-change', sheets);
  await flushPromises();
}
const disabled = (testId: string) => wrapper.get(`[data-testid="${testId}"]`).attributes('disabled') !== undefined;
const column = (label: string) => {
  const index = wrapper.findAll('thead th').findIndex(cell => cell.text() === label);
  return wrapper.findAll('tbody tr').map(row => row.findAll('td')[index].text());
};
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]');
const dialogButton = (text: string) =>
  [...dialog()!.querySelectorAll('button')].find(item => item.textContent?.includes(text))!;
async function confirmPublish() {
  await button(wrapper, '批量发布').trigger('click');
  await flushPromises();
  dialogButton('确认发布').click();
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  auth.permissions = new Set([generate, publish, 'procurement.manage_packagingpurchase']);
  mockSheets(draft, published);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
  document.body.innerHTML = '';
});

describe('供应商采购表：查询范围', () => {
  it('从采购订单进入时先准备默认草稿，再查询；不会自动发布', async () => {
    await open('/list?purchase_order_id=order-1');
    expect(api.ensureDefaultPurchaseSheets).toHaveBeenCalledExactlyOnceWith('order-1');
    expect(lastQuery()).toEqual({ page: 1, page_size: 50, purchase_order_id: 'order-1', is_current: true });
    expect(api.batchPublishSupplierPurchaseSheets).not.toHaveBeenCalled();
  });

  it.each([
    ['没有订单范围', '/list', [generate]],
    ['没有生成权限', '/list?purchase_order_id=order-1', []],
    ['包材采购', '/list?purchase_order_id=order-1&purchase_scope=PACKAGING', [generate]]
  ])('不自动生成：%s', async (_name, url, permissions) => {
    auth.permissions = new Set(permissions);
    await open(url);
    expect(api.ensureDefaultPurchaseSheets).not.toHaveBeenCalled();
    expect(api.fetchSupplierPurchaseSheets).toHaveBeenCalledTimes(1);
  });

  it('按采购需求查看各批采购表，显示批次号', async () => {
    mockSheets(
      { ...draft, purchase_batch_number: 2 },
      { ...published, purchase_batch_number: 3 },
      { ...draft, id: 'none' }
    );
    await open('/list?purchase_group_id=group-1');
    expect(api.ensureDefaultPurchaseSheets).not.toHaveBeenCalled();
    expect(lastQuery()).toMatchObject({ purchase_group_id: 'group-1' });
    expect(column('采购批次')).toEqual(['第 2 批', '第 3 批', '—']);
  });

  it('包材采购带上范围和会话号', async () => {
    await open('/list?purchase_scope=PACKAGING&batch_session_id=batch-1');
    expect(lastQuery()).toMatchObject({ purchase_scope: 'PACKAGING', batch_session_id: 'batch-1' });
  });

  it('换到另一张采购订单时回到第一页，并清掉已勾选的行', async () => {
    const { router } = await open('/list?purchase_group_id=group-1&page=2');
    expect(lastQuery()).toMatchObject({ purchase_group_id: 'group-1', page: 2 });
    await select([draft]);
    await router.push('/list?purchase_group_id=group-2');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ purchase_group_id: 'group-2', page: 1 });
    expect(router.currentRoute.value.query).toEqual({ purchase_group_id: 'group-2' });
    expect(wrapper.get('[data-testid="sheet-selection"]').text()).toContain('已选择 0 张');
  });

  it('准备草稿期间又换了订单，只查询最后一次', async () => {
    let finish!: () => void;
    vi.mocked(api.ensureDefaultPurchaseSheets).mockReturnValueOnce(
      new Promise(resolve => {
        finish = () => resolve(undefined as never);
      })
    );
    const { router } = await open('/list?purchase_order_id=order-1');
    await router.push('/list?purchase_order_id=order-2');
    await flushPromises();
    finish();
    await flushPromises();
    expect(api.fetchSupplierPurchaseSheets).toHaveBeenCalledTimes(1);
    expect(lastQuery()).toMatchObject({ purchase_order_id: 'order-2' });
    expect(wrapper.text()).toContain('CGDD-1');
  });

  it('缺少模板等生成失败直接显示原因，不显示假成功列表', async () => {
    vi.mocked(api.ensureDefaultPurchaseSheets).mockRejectedValueOnce(new Error('暂无可用采购合同模板'));
    await open('/list?purchase_order_id=order-1');
    expect(wrapper.text()).toContain('暂无可用采购合同模板');
    expect(api.fetchSupplierPurchaseSheets).not.toHaveBeenCalled();
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('CGDD-1');
  });
});

describe('供应商采购表：列表', () => {
  it('金额统一显示两位，零和待结算分开且不改后端值', async () => {
    const values = ['0', '12.3456', '999.9950', '123456789012345678.1234', null];
    const items = values.map((total_amount, index) => ({ ...draft, id: `amount-${index}`, total_amount }));
    mockSheets(...items);
    await open();
    expect(column('金额')).toEqual(['¥0.00', '¥12.35', '¥1,000.00', '¥123,456,789,012,345,678.12', '待结算']);
    expect(items.map(item => item.total_amount)).toEqual(values);
  });

  it('打样单显示打样单号，生产任务号缺失时用快照', async () => {
    const snapshot = (order: object) => ({ content_snapshot: { order } }) as Partial<SupplierPurchaseSheet>;
    mockSheets(
      { ...draft, ...snapshot({ source_type: 'SAMPLE', source_number: 'DY-1' }) },
      { ...draft, id: 'b', ...snapshot({ production_task_number: 'HT-1' }) },
      { ...draft, id: 'c' }
    );
    await open();
    expect(column('任务/打样单号')).toEqual(['DY-1', 'HT-1', '—']);
  });

  it('草稿可编辑，发布后只能查看；包材采购表带上范围参数', async () => {
    const { router } = await open('/list?purchase_scope=PACKAGING&batch_session_id=batch-1');
    const push = vi.spyOn(router, 'push').mockResolvedValue(undefined);
    const labels = wrapper
      .findAllComponents(RowActions)
      .map(item => (item.props() as { actions: RowAction[] }).actions.map(action => action.label));
    expect(labels).toEqual([
      ['编辑', '下载 Excel'],
      ['查看', '下载 Excel']
    ]);
    expect(wrapper.text()).not.toContain('PDF');
    wrapper.findComponent(RowActions).vm.$emit('select', 'edit');
    expect(push).toHaveBeenCalledWith({
      name: 'supplier-purchase-sheet-editor',
      params: { id: 'draft' },
      query: { purchase_scope: 'PACKAGING', batch_session_id: 'batch-1' }
    });
  });

  it('下载单张 Excel，文件名带版本号；下载中不能再操作', async () => {
    let finish!: (blob: Blob) => void;
    vi.mocked(api.downloadSupplierPurchaseSheetXlsx).mockReturnValue(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    await open();
    expect(rowActionKeys(wrapper)).toEqual(['edit', 'xlsx']);
    wrapper.findComponent(RowActions).vm.$emit('select', 'xlsx');
    await flushPromises();
    wrapper.findComponent(RowActions).vm.$emit('select', 'xlsx');
    wrapper.findComponent({ name: 'ElPagination' }).vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(api.downloadSupplierPurchaseSheetXlsx).toHaveBeenCalledExactlyOnceWith('draft');
    expect(api.fetchSupplierPurchaseSheets).toHaveBeenCalledTimes(1);
    finish(new Blob());
    await flushPromises();
    expect(downloadBlob).toHaveBeenCalledWith(expect.any(Blob), 'CGDD-1_V1.xlsx');
  });

  it('仅选已发布采购表才可打包下载 Excel', async () => {
    vi.mocked(api.batchDownloadSupplierPurchaseSheets).mockResolvedValue(new Blob());
    await open();
    expect(disabled('sheet-batch-download')).toBe(true);
    await select([draft, published]);
    expect(disabled('sheet-batch-download')).toBe(true);
    await select([published]);
    expect(disabled('sheet-batch-download')).toBe(false);
    await button(wrapper, '批量下载Excel').trigger('click');
    await flushPromises();
    expect(api.batchDownloadSupplierPurchaseSheets).toHaveBeenCalledExactlyOnceWith(['published']);
    expect(downloadBlob).toHaveBeenCalledWith(expect.any(Blob), '供应商采购表Excel.zip');
  });
});

describe('供应商采购表：批量发布', () => {
  it('只能选 1 至 100 张草稿，并且要有发布权限', async () => {
    await open();
    await select([draft, published]);
    expect(disabled('sheet-batch-publish')).toBe(true);
    await select(Array.from({ length: 101 }, (_, index) => ({ ...draft, id: `d${index}` })));
    expect(disabled('sheet-batch-publish')).toBe(true);
    await select([draft]);
    expect(disabled('sheet-batch-publish')).toBe(false);
    wrapper.unmount();
    auth.permissions.delete(publish);
    await open();
    await select([draft]);
    expect(disabled('sheet-batch-publish')).toBe(true);
    expect(wrapper.text()).toContain('当前账号没有发布权限');
  });

  it('确认后发布并刷新；失败时弹窗保留原因', async () => {
    vi.mocked(api.batchPublishSupplierPurchaseSheets)
      .mockRejectedValueOnce({ response: { data: { error: { field_errors: { ids: ['缺少供应商电话'] } } } } })
      .mockResolvedValueOnce([draft] as never);
    const success = vi.spyOn(ElMessage, 'success');
    await open();
    await select([draft]);
    await confirmPublish();
    expect(dialog()!.textContent).toContain('缺少供应商电话');
    expect(api.fetchSupplierPurchaseSheets).toHaveBeenCalledTimes(1);
    dialogButton('确认发布').click();
    await flushPromises();
    expect(success).toHaveBeenCalledWith('已发布 1 张供应商采购表。');
    expect(api.fetchSupplierPurchaseSheets).toHaveBeenCalledTimes(2);
    expect(dialog()).toBeNull();
  });

  it('包材采购表已被别人发布时刷新列表，提示重新勾选草稿', async () => {
    const remaining = { ...draft, id: 'remaining', sheet_number: 'CGDD-3' };
    vi.mocked(api.fetchSupplierPurchaseSheets)
      .mockResolvedValueOnce({ data: [draft, remaining], meta: { total: 2, total_pages: 1 } } as never)
      .mockResolvedValueOnce({ data: [published, remaining], meta: { total: 2, total_pages: 1 } } as never);
    const message = '只有草稿采购表可以批量发布：CGDD-1。';
    vi.mocked(api.batchPublishSupplierPurchaseSheets).mockRejectedValueOnce({
      response: { data: { error: { field_errors: { ids: [message] } } } }
    });
    const warning = vi.spyOn(ElMessage, 'warning');
    await open('/list?purchase_scope=PACKAGING&batch_session_id=batch-1');
    await select([draft, remaining]);
    await confirmPublish();
    expect(api.batchPublishSupplierPurchaseSheets).toHaveBeenCalledExactlyOnceWith(['draft', 'remaining']);
    expect(api.fetchSupplierPurchaseSheets).toHaveBeenCalledTimes(2);
    expect(column('状态')).toEqual(['已发布', '草稿']);
    expect(button(wrapper, '批量发布').text()).toBe('批量发布（0）');
    expect(warning).toHaveBeenCalledWith(
      expect.objectContaining({ message: `${message}列表已刷新，请重新勾选草稿采购表。` })
    );
    await select([remaining]);
    expect(disabled('sheet-batch-publish')).toBe(false);
  });

  it('刷新后表格里的勾也一起清掉', async () => {
    vi.mocked(api.batchPublishSupplierPurchaseSheets).mockResolvedValue([draft] as never);
    await open();
    await wrapper.get('tbody .el-checkbox input').setValue(true);
    expect(button(wrapper, '批量发布').text()).toBe('批量发布（1）');
    await confirmPublish();
    expect(wrapper.find('tbody .el-checkbox.is-checked').exists()).toBe(false);
    expect(button(wrapper, '批量发布').text()).toBe('批量发布（0）');
  });
});
