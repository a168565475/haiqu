import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/purchaseReturns';
import PurchaseReturnConfirmDialog from '@/components/procurement/PurchaseReturnConfirmDialog.vue';
import { button } from '@/test/list-page';
import PurchaseReturns from './index.vue';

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
  production_task_number: 'SC01',
  order_number: 'CG01',
  inbound_number: 'RK01',
  status: 'QUALITY_GENERATED',
  created_at: '2026-11-01T01:20:00Z',
  confirmed_at: null,
  completed_at: null,
  lines: [{ id: 'line-1', part_name: '螺钉', quantity: '1' }]
};
const listOf = (...rows: object[]) => ({ data: rows, meta: { total: rows.length } }) as never;
const contextUrl = '/purchase-return-records?purchase_order_id=order-context&from=inbound';

let wrapper: VueWrapper;
let router: Router;

async function open(url = contextUrl) {
  const blank = { render: () => null };
  const names = ['purchase-return-records', 'purchase-inbounds', 'packaging-purchases', 'purchase-orders'];
  router = createRouter({
    history: createMemoryHistory(),
    routes: names.map(name => ({ path: `/${name}`, name, component: blank }))
  });
  await router.push(url);
  wrapper = mount(PurchaseReturns, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}

const lastQuery = () => vi.mocked(api.fetchPurchaseReturns).mock.lastCall![0];
const searchInput = () => wrapper.get('input[aria-label="搜索退货记录"]');
const dialog = () => wrapper.findComponent(PurchaseReturnConfirmDialog);

beforeEach(() => {
  vi.resetAllMocks();
  auth.permissions = [
    'procurement.view_purchaseorder',
    'access_control.confirm_purchasereturn',
    'access_control.complete_purchasereturn'
  ];
  vi.mocked(api.fetchPurchaseReturns).mockResolvedValue(listOf(record));
  vi.mocked(api.fetchReturnOptions).mockResolvedValue({ suppliers: [] });
  vi.mocked(api.fetchPurchaseReturn).mockResolvedValue({ data: record, etag: 'frozen-version' } as never);
});
afterEach(() => {
  wrapper.unmount();
  ElMessage.closeAll();
});

describe('退货明细加载与搜索', () => {
  it('每条退货物料的品名能悬停，规格按同一行的规格或尺寸材质显示', async () => {
    const lines = [
      { id: 'line-1', part_name: '螺钉', specification: 'M6', material: '钢' },
      {
        id: 'line-2',
        part_name: '扣件',
        specification: '扣件',
        material: '尼龙',
        material_attributes_snapshot: { fields: [{ key: 'size', label: '尺寸', value: '30 mm' }] }
      }
    ];
    vi.mocked(api.fetchPurchaseReturns).mockResolvedValue(
      listOf({ ...record, production_task_number: '', sample_number: 'DY01', lines })
    );
    await open();
    const row = wrapper.get('.el-table__body tbody tr');
    for (const value of ['DY01', 'TH01', 'CG01', 'RK01', '2 项', '钢、尼龙', '2026-11-01 09:20']) {
      expect(row.text()).toContain(value);
    }
    const names = row.get('[data-testid="return-materials"]').findAll('.bom-attributes-anchor');
    expect(names.map(name => name.text())).toEqual(['螺钉', '扣件']);
    expect(row.get('[data-testid="return-specifications"]').text()).toBe('M6、尺寸 30 mm / 材质 尼龙');
    await names[1].trigger('mouseenter');
    await vi.waitFor(() => expect(document.querySelector('.bom-attribute-list')?.textContent).toContain('尺寸：30 mm'));
  });

  it('供应商选项失败不清空列表，并可单独重试', async () => {
    vi.mocked(api.fetchReturnOptions).mockRejectedValueOnce(new Error('选项失败'));
    await open();
    expect(wrapper.get('.el-table__body').text()).toContain('TH01');
    expect(wrapper.text()).toContain('供应商筛选选项加载失败，请刷新重试。');
    await button(wrapper, '重试供应商').trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('供应商筛选选项加载失败');
    expect(api.fetchPurchaseReturns).toHaveBeenCalledTimes(1);
  });

  it('列表失败可重试，迟到的旧请求不能覆盖新结果', async () => {
    vi.mocked(api.fetchPurchaseReturns).mockRejectedValueOnce(new Error('列表失败'));
    await open();
    expect(wrapper.text()).toContain('退货明细加载失败，请重试。');
    expect(wrapper.text()).not.toContain('共 ');
    let finish!: (value: never) => void;
    vi.mocked(api.fetchPurchaseReturns).mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    await button(wrapper, '重新加载').trigger('click');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    finish(listOf({ ...record, return_number: '迟到的旧单' }));
    await flushPromises();
    expect(wrapper.get('.el-table__body').text()).toContain('TH01');
    expect(wrapper.text()).not.toContain('迟到的旧单');
  });

  it('回车从第一页查询，保留筛选和采购单上下文，输入法选词不误查', async () => {
    await open(`${contextUrl}&supplier=supplier-1&status=COMPLETED&page=2`);
    vi.mocked(api.fetchPurchaseReturns).mockClear();
    await searchInput().setValue('  TH02  ');
    await searchInput().trigger('keydown', { key: 'Enter', isComposing: true });
    expect(api.fetchPurchaseReturns).not.toHaveBeenCalled();
    await searchInput().trigger('keydown', { key: 'Enter' });
    await flushPromises();
    expect(api.fetchPurchaseReturns).toHaveBeenCalledTimes(1);
    expect(lastQuery()).toEqual({
      q: 'TH02',
      page: 1,
      page_size: 50,
      supplier_id: 'supplier-1',
      status: 'COMPLETED',
      purchase_order_id: 'order-context'
    });
  });

  it('清空搜索词立即查询第一页，并保留其他筛选', async () => {
    await open(`${contextUrl}&supplier=supplier-1&status=COMPLETED&q=TH&page=2`);
    vi.mocked(api.fetchPurchaseReturns).mockClear();
    await wrapper.get('.list-search').trigger('mouseenter');
    await wrapper.get('.list-search .el-input__clear').trigger('click');
    await flushPromises();
    expect(api.fetchPurchaseReturns).toHaveBeenCalledTimes(1);
    expect(lastQuery()).toMatchObject({
      q: undefined,
      page: 1,
      supplier_id: 'supplier-1',
      status: 'COMPLETED',
      purchase_order_id: 'order-context'
    });
  });

  it('同一页签换到另一张采购订单时，按新单重新读取', async () => {
    await open('/purchase-return-records?purchase_order_id=order-1&from=orders&q=TH&page=2');
    await router.push('/purchase-return-records?purchase_order_id=order-2&from=orders');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ purchase_order_id: 'order-2', page: 1, q: undefined });
  });
});

describe('退货推进', () => {
  it('保留冻结版本，取消不写入，确认后刷新列表', async () => {
    await open();
    await button(wrapper, '确认').trigger('click');
    await flushPromises();
    expect(dialog().props('visible')).toBe(true);
    dialog().vm.$emit('cancel');
    await flushPromises();
    expect(dialog().props('visible')).toBe(false);
    expect(api.advancePurchaseReturn).not.toHaveBeenCalled();

    await button(wrapper, '确认').trigger('click');
    await flushPromises();
    dialog().vm.$emit('confirm');
    await flushPromises();
    expect(api.advancePurchaseReturn).toHaveBeenCalledWith('return-1', 'confirm', 'frozen-version');
    expect(api.fetchPurchaseReturns).toHaveBeenCalledTimes(2);
    expect(document.body.textContent).toContain('已确认退货，待退货完成。');
  });

  it('状态已被别人更新时不弹确认，提示并刷新', async () => {
    vi.mocked(api.fetchPurchaseReturn).mockResolvedValue({
      data: { ...record, status: 'PROCUREMENT_CONFIRMED' },
      etag: 'v2'
    } as never);
    await open();
    await button(wrapper, '确认').trigger('click');
    await flushPromises();
    expect(dialog().props('visible')).toBe(false);
    expect(document.body.textContent).toContain('退货状态已更新，请查看最新记录。');
    expect(api.fetchPurchaseReturns).toHaveBeenCalledTimes(2);
  });

  it('提交失败显示后端原因并刷新，按钮恢复可用', async () => {
    vi.mocked(api.advancePurchaseReturn).mockRejectedValue({
      isAxiosError: true,
      response: { status: 412, data: { error: { message: '退货单已被修改' } } }
    });
    await open();
    await button(wrapper, '确认').trigger('click');
    await flushPromises();
    dialog().vm.$emit('confirm');
    await flushPromises();
    expect(document.body.textContent).toContain('退货单已被修改');
    expect(api.fetchPurchaseReturns).toHaveBeenCalledTimes(2);
    expect(button(wrapper, '确认').attributes('disabled')).toBeUndefined();
  });

  it('推进期间不能查询和翻页', async () => {
    await open();
    await button(wrapper, '确认').trigger('click');
    await flushPromises();
    await wrapper.get('form').trigger('submit');
    await button(wrapper, '重置').trigger('click');
    wrapper.findComponent({ name: 'ElPagination' }).vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(searchInput().attributes('disabled')).toBeDefined();
    expect(api.fetchPurchaseReturns).toHaveBeenCalledTimes(1);
  });

  it('已完成的只能查看；没有对应权限时按钮停用并说明', async () => {
    auth.permissions = ['procurement.view_purchaseorder'];
    vi.mocked(api.fetchPurchaseReturns).mockResolvedValue(
      listOf({ ...record, status: 'COMPLETED' }, { ...record, id: 'return-2', status: 'PROCUREMENT_CONFIRMED' })
    );
    await open();
    const blocked = button(wrapper, '完成');
    expect(blocked.attributes('disabled')).toBeDefined();
    expect(blocked.attributes('title')).toBe('没有此退货操作权限');
    await button(wrapper, '查看').trigger('click');
    expect(dialog().props()).toMatchObject({ visible: true, action: 'view' });
    expect(api.fetchPurchaseReturn).not.toHaveBeenCalled();
  });
});

describe('范围与返回', () => {
  it.each([
    { query: 'from=inbound', scope: undefined, label: '返回采购入库', target: 'purchase-inbounds' },
    { query: 'from=orders', scope: 'STANDARD', label: '返回采购需求', target: 'purchase-orders' },
    {
      query: 'from=orders&purchase_scope=PACKAGING',
      scope: 'PACKAGING',
      label: '返回包材采购',
      target: 'packaging-purchases'
    }
  ])('$query 决定读取范围和返回位置', async item => {
    await open(`/purchase-return-records?${item.query}`);
    expect(lastQuery().purchase_scope).toBe(item.scope);
    await button(wrapper, item.label).trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.name).toBe(item.target);
  });

  it('只有包材权限时默认读包材，且能推进包材退货', async () => {
    auth.permissions = ['procurement.manage_packagingpurchase'];
    vi.mocked(api.fetchPurchaseReturns).mockResolvedValue(listOf({ ...record, purchase_scope: 'PACKAGING' }));
    await open('/purchase-return-records');
    expect(lastQuery().purchase_scope).toBe('PACKAGING');
    expect(api.fetchReturnOptions).toHaveBeenCalledWith('PACKAGING');
    expect(button(wrapper, '确认').attributes('disabled')).toBeUndefined();
  });

  it('没有权限时不请求数据', async () => {
    auth.permissions = [];
    await open();
    expect(wrapper.text()).toContain('无权查看退货明细');
    expect(api.fetchPurchaseReturns).not.toHaveBeenCalled();
    expect(api.fetchReturnOptions).not.toHaveBeenCalled();
  });
});
