import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/suppliers';
import { button, mountListPage } from '@/test/list-page';
import SupplierList from './index.vue';

const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  permissions: new Set<string>(),
  hasPermission: (name: string): boolean => auth.permissions.has(name)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/suppliers', () => ({
  fetchSuppliers: vi.fn(),
  fetchSupplierOptions: vi.fn(),
  fetchSupplierStats: vi.fn()
}));
vi.mock('@/components/procurement/SupplierCreateDrawer.vue', () => ({
  default: {
    name: 'SupplierDrawer',
    props: ['visible', 'supplierId'],
    emits: ['update:visible', 'created'],
    render: () => null
  }
}));

const view = 'procurement.view_supplier';
const add = 'procurement.add_supplier';
const change = 'procurement.change_supplier';
const supplier = {
  id: 's1',
  supplier_number: 'GYS001',
  supplier_name: '测试供应商',
  supplier_type_display: '材料供应商',
  supplier_category_labels: ['管材', '五金'],
  payment_cycle_display: '月结',
  phone: '',
  is_disabled: true,
  submitted_by_name: '采购员',
  updated_at: '2026-10-26T00:00:00Z'
};

let wrapper: VueWrapper;
async function open(url = '/list') {
  const page = await mountListPage(SupplierList, url, ['home']);
  wrapper = page.wrapper;
  return page;
}
const drawer = () => wrapper.findComponent({ name: 'SupplierDrawer' });
const lastQuery = () => vi.mocked(api.fetchSuppliers).mock.lastCall![0];

beforeEach(() => {
  vi.clearAllMocks();
  auth.permissions = new Set([view, add, change]);
  vi.mocked(api.fetchSuppliers).mockResolvedValue({ data: [supplier], meta: { total: 120 } } as never);
  vi.mocked(api.fetchSupplierOptions).mockResolvedValue({
    supplier_types: [],
    supplier_categories: [],
    payment_cycles: [],
    next_supplier_number: ''
  });
  vi.mocked(api.fetchSupplierStats).mockResolvedValue({ total: 120, material: 80, finished: 40, disabled: 3 });
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('供应商列表', () => {
  it('显示字段和统计与旧页一致', async () => {
    await open();
    expect(wrapper.findAll('thead th').map(cell => cell.text())).toEqual([
      '供应商编号',
      '供应商名称',
      '供应商类型',
      '供应商类别',
      '付款周期',
      '联系电话',
      '状态',
      '提交人',
      '更新时间',
      '操作'
    ]);
    const row = wrapper.get('tbody tr').text();
    for (const text of ['GYS001', '管材、五金', '月结', '—', '禁用', '2026-10-26 08:00']) expect(row).toContain(text);
    expect(wrapper.get('[aria-label="供应商统计"]').text()).toBe('供应商总数120材料供应商80成品供应商40已禁用3');
  });

  it('查询参数与旧页一致，状态区分全部、正常和禁用', async () => {
    await open();
    expect(lastQuery()).toEqual({
      page: 1,
      page_size: 50,
      q: undefined,
      supplier_type: '',
      category: '',
      payment_cycle: '',
      is_disabled: '',
      ordering: '-supplier_number'
    });
    wrapper.unmount();
    await open('/list?is_disabled=false&supplier_type=MATERIAL');
    expect(lastQuery()).toMatchObject({ is_disabled: false, supplier_type: 'MATERIAL' });
    wrapper.unmount();
    await open('/list?is_disabled=true');
    expect(lastQuery()).toMatchObject({ is_disabled: true });
  });

  it('翻页失败后重试仍查同一页', async () => {
    await open();
    vi.mocked(api.fetchSuppliers).mockRejectedValueOnce(new Error('失败'));
    wrapper.findComponent({ name: 'ElPagination' }).vm.$emit('update:current-page', 3);
    await flushPromises();
    expect(wrapper.text()).toContain('供应商列表加载失败，请稍后重试。');
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ page: 3 });
    expect(wrapper.text()).toContain('GYS001');
  });

  it('当前页超出总数时退到最后一页；返回内容不完整按失败处理', async () => {
    await open('/list?page=9');
    expect(vi.mocked(api.fetchSuppliers).mock.calls.map(([query]) => query.page)).toEqual([9, 3]);
    vi.mocked(api.fetchSuppliers).mockResolvedValueOnce({ data: [] } as never);
    await button(wrapper, '刷新').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('供应商列表加载失败，请稍后重试。');
  });

  it('选项和统计失败不影响列表，刷新会全部重取', async () => {
    vi.mocked(api.fetchSupplierOptions).mockRejectedValueOnce(new Error('失败'));
    vi.mocked(api.fetchSupplierStats).mockResolvedValueOnce({ total: -1 } as never);
    await open();
    expect(wrapper.text()).toContain('筛选选项加载失败，请刷新重试。 供应商统计加载失败，请刷新重试。');
    expect(wrapper.text()).toContain('供应商总数—');
    expect(wrapper.text()).toContain('GYS001');
    await button(wrapper, '刷新').trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('请刷新重试');
    for (const request of [api.fetchSuppliers, api.fetchSupplierOptions, api.fetchSupplierStats]) {
      expect(request).toHaveBeenCalledTimes(2);
    }
  });

  it('旧的新建链接直接打开抽屉；关闭后翻页不会再次弹出', async () => {
    const { router } = await open('/list?create=1');
    expect(drawer().props()).toEqual({ visible: true, supplierId: '' });
    drawer().vm.$emit('update:visible', false);
    wrapper.findComponent({ name: 'ElPagination' }).vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ create: '1', page: '2' });
    expect(drawer().props('visible')).toBe(false);
  });

  it('旧的编辑链接和列表内编辑都打开对应供应商，保存后全部刷新', async () => {
    const { router } = await open();
    await router.push('/list?edit=s9');
    await flushPromises();
    expect(drawer().props()).toEqual({ visible: true, supplierId: 's9' });
    drawer().vm.$emit('update:visible', false);
    await flushPromises();
    await button(wrapper, '编辑').trigger('click');
    expect(drawer().props()).toEqual({ visible: true, supplierId: 's1' });
    vi.clearAllMocks();
    drawer().vm.$emit('created');
    await flushPromises();
    for (const request of [api.fetchSuppliers, api.fetchSupplierOptions, api.fetchSupplierStats]) {
      expect(request).toHaveBeenCalledTimes(1);
    }
  });

  it('没有新增或修改权限时，链接也不能打开抽屉', async () => {
    auth.permissions = new Set([view]);
    await open('/list?create=1');
    expect(drawer().exists()).toBe(false);
    expect(() => button(wrapper, '新建供应商')).toThrow();
    expect(() => button(wrapper, '编辑')).toThrow();
    wrapper.unmount();
    auth.permissions = new Set([view, add]);
    await open('/list?edit=s1');
    expect(drawer().props('visible')).toBe(false);
  });

  it('没有查看权限时不请求数据', async () => {
    auth.permissions = new Set([add]);
    await open();
    expect(wrapper.text()).toContain('无权查看供应商');
    expect(api.fetchSuppliers).not.toHaveBeenCalled();
    expect(api.fetchSupplierStats).not.toHaveBeenCalled();
  });
});
