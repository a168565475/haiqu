import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPurchaseContractTemplates } from '@/api/purchaseOrders';
import { button, mountListPage } from '@/test/list-page';
import TemplateList from './index.vue';

const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  permissions: new Set<string>(),
  moduleCan: (name: string): boolean => auth.permissions.has(name)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/purchaseOrders', () => ({ fetchPurchaseContractTemplates: vi.fn() }));
const drawer = vi.hoisted(() => (name: string) => ({
  default: { name, props: ['visible', 'templateId'], emits: ['update:visible', 'created'], render: () => null }
}));
vi.mock('@/components/procurement/PurchaseContractTemplateCreateDrawer.vue', () => drawer('EditDrawer'));
vi.mock('@/components/procurement/PurchaseContractTemplateHistoryDrawer.vue', () => drawer('HistoryDrawer'));

const permission = (action: string) => `procurement.${action}_purchasecontracttemplate`;
const template = {
  id: 't1',
  template_name: '面料采购合同',
  supplier_categories: ['FABRIC', 'NEW_TYPE'],
  status: 'ACTIVE',
  status_display: '',
  current_version: { version_name: '初始版' },
  versions: [{}, {}],
  updated_by_name: '',
  updated_at: '2026-10-26T00:00:00Z'
};

let wrapper: VueWrapper;
async function open(url = '/list') {
  const page = await mountListPage(TemplateList, url, ['purchase-orders']);
  wrapper = page.wrapper;
  return page;
}
/** 统计请求每页只取 1 条，用它和列表请求区分 */
const listQueries = () =>
  vi
    .mocked(fetchPurchaseContractTemplates)
    .mock.calls.map(([query]) => query!)
    .filter(query => query.page_size !== 1);
const editDrawer = () => wrapper.findComponent({ name: 'EditDrawer' });
const historyDrawer = () => wrapper.findComponent({ name: 'HistoryDrawer' });

beforeEach(() => {
  vi.clearAllMocks();
  auth.permissions = new Set([permission('view'), permission('add'), permission('change')]);
  vi.mocked(fetchPurchaseContractTemplates).mockImplementation(async query => {
    const totals: Record<string, number> = { ACTIVE: 50, INACTIVE: 10 };
    return { data: [template], meta: { total: totals[query?.status ?? ''] ?? 60 } } as never;
  });
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('采购合同模板列表', () => {
  it('显示字段、统计和说明', async () => {
    await open();
    const row = wrapper.get('tbody tr').text();
    for (const text of ['面料采购合同', '面料、NEW_TYPE', '初始版', '启用', '2 个', '—', '2026-10-26 08:00']) {
      expect(row).toContain(text);
    }
    expect(wrapper.get('[aria-label="模板统计"]').text()).toBe('模板总数60已启用50已停用10');
    expect(wrapper.text()).toContain('已生成采购表保留原模板内容');
  });

  it('没有类别是通用模板，没有版本名显示未命名版本', async () => {
    vi.mocked(fetchPurchaseContractTemplates).mockResolvedValue({
      data: [{ ...template, supplier_categories: [], current_version: null }],
      meta: { total: 1 }
    } as never);
    await open();
    expect(wrapper.get('tbody tr').text()).toContain('通用模板');
    expect(wrapper.get('tbody tr').text()).toContain('未命名版本');
  });

  it('点查询按钮后才请求，并去掉首尾空格', async () => {
    await open();
    expect(listQueries()).toEqual([{ q: undefined, status: undefined, page: 1, page_size: 50 }]);
    await wrapper.get('.list-search input').setValue('  面料 ');
    wrapper.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'INACTIVE');
    await flushPromises();
    expect(listQueries()).toHaveLength(1);
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(listQueries().at(-1)).toEqual({ q: '面料', status: 'INACTIVE', page: 1, page_size: 50 });
  });

  it('页码超出范围：接口返回 404 时回到第一页，返回空页时退到最后一页', async () => {
    vi.mocked(fetchPurchaseContractTemplates).mockRejectedValueOnce({ response: { status: 404 } });
    const { router } = await open('/list?page=9');
    expect(listQueries().map(query => query.page)).toEqual([9, 1]);
    expect(router.currentRoute.value.query).toEqual({});
    expect(wrapper.text()).toContain('面料采购合同');
    wrapper.unmount();
    vi.mocked(fetchPurchaseContractTemplates).mockClear();
    await open('/list?page=9');
    expect(listQueries().map(query => query.page)).toEqual([9, 2]);
  });

  it('列表和统计各自报错，刷新后恢复', async () => {
    vi.mocked(fetchPurchaseContractTemplates)
      .mockRejectedValueOnce(new Error('列表失败'))
      .mockRejectedValueOnce(new Error('统计失败'));
    await open();
    expect(wrapper.text()).toContain('采购模板加载失败，请刷新重试。');
    expect(wrapper.text()).toContain('部分统计加载失败，请刷新重试。');
    expect(wrapper.get('[aria-label="模板统计"]').text()).toBe('模板总数—已启用50已停用10');
    await button(wrapper, '刷新').trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('请刷新重试');
  });

  it('新建、编辑和版本记录同一时间只能打开一个，保存后刷新列表和统计', async () => {
    await open();
    await button(wrapper, '版本记录').trigger('click');
    expect(historyDrawer().props()).toEqual({ visible: true, templateId: 't1' });
    expect(button(wrapper, '新建模板').attributes('disabled')).toBeDefined();
    expect(button(wrapper, '编辑模板').attributes('disabled')).toBeDefined();
    historyDrawer().vm.$emit('update:visible', false);
    await flushPromises();
    await button(wrapper, '编辑模板').trigger('click');
    expect(editDrawer().props()).toEqual({ visible: true, templateId: 't1' });
    editDrawer().vm.$emit('update:visible', false);
    await flushPromises();
    await button(wrapper, '新建模板').trigger('click');
    expect(editDrawer().props()).toEqual({ visible: true, templateId: '' });
    vi.mocked(fetchPurchaseContractTemplates).mockClear();
    editDrawer().vm.$emit('created');
    await flushPromises();
    expect(fetchPurchaseContractTemplates).toHaveBeenCalledTimes(4);
  });

  it('按权限显示新建和编辑；没有查看权限时不请求', async () => {
    auth.permissions = new Set([permission('view')]);
    const { router } = await open();
    expect(() => button(wrapper, '新建模板')).toThrow();
    expect(() => button(wrapper, '编辑模板')).toThrow();
    expect(button(wrapper, '版本记录').exists()).toBe(true);
    await button(wrapper, '返回').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.name).toBe('purchase-orders');
    wrapper.unmount();
    vi.mocked(fetchPurchaseContractTemplates).mockClear();
    auth.permissions.clear();
    await open();
    expect(wrapper.text()).toContain('无权查看采购合同模板');
    expect(fetchPurchaseContractTemplates).not.toHaveBeenCalled();
  });
});
