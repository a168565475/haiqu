import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchBomPurchaseFlags } from '@/api/bomPurchasing';
import * as api from '@/api/boms';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import BomList from './index.vue';

const auth = vi.hoisted(() => ({ denied: [] as string[] }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ hasPermission: (key: string) => !auth.denied.includes(key) })
}));
vi.mock('@/api/bomPurchasing', () => ({ fetchBomPurchaseFlags: vi.fn(() => Promise.resolve({})) }));
vi.mock('@/api/boms', async original => ({
  ...(await original<typeof import('@/api/boms')>()),
  fetchBoms: vi.fn(),
  fetchBomFilterOptions: vi.fn(),
  fetchBomForEdit: vi.fn(),
  deleteBom: vi.fn(),
  fetchBomPurchaseProblems: vi.fn().mockResolvedValue({})
}));

const row = {
  id: 'b1',
  bom_number: 'BOM-01',
  status: 'PENDING_CONFIRMATION',
  production_task_number: 'HT-01',
  product_name_snapshot: '测试椅',
  order_quantity: '100',
  section_summary: []
};
const page = (total: number, data: object[] = [row]) => ({ data, meta: { total, total_pages: 1 } }) as never;
let wrapper: VueWrapper;

async function open(url = '/list') {
  const mounted = await mountListPage(BomList, url, ['bom-create', 'bom-preview', 'bom-edit', 'product-catalog']);
  wrapper = mounted.wrapper;
  return mounted;
}

beforeEach(() => {
  vi.clearAllMocks();
  auth.denied = [];
  vi.mocked(api.fetchBoms).mockResolvedValue(page(1));
  vi.mocked(api.fetchBomFilterOptions).mockResolvedValue({
    product_categories: [{ id: 'same-id', category_name: '椅子' }],
    product_catalog_categories: [{ id: 'same-id', category_name: '椅子' }]
  });
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

describe('BOM 列表', () => {
  it('已确认的 BOM 有采购用不了的行时在状态下面提示，查询失败不影响列表', async () => {
    const verified = { ...row, id: 'b2', bom_number: 'BOM-02', status: 'VERIFIED' };
    vi.mocked(api.fetchBoms).mockResolvedValue(page(2, [row, verified]));
    vi.mocked(api.fetchBomPurchaseProblems).mockResolvedValueOnce({
      b2: ['五金件第 1 行「铆钉」：还缺单个材料重量（kg）']
    });
    await open();
    await flushPromises();
    expect(api.fetchBomPurchaseProblems).toHaveBeenCalledWith(['b2']);
    expect(wrapper.text()).toContain('1 行采购用不了');
    vi.mocked(api.fetchBomPurchaseProblems).mockRejectedValueOnce(new Error('失败'));
    wrapper.unmount();
    await open();
    await flushPromises();
    expect(wrapper.text()).toContain('BOM-02');
    expect(wrapper.text()).not.toContain('采购用不了');
  });

  it('采购标了有问题的行写在状态下面，点一下到那一行；没有修改权限的只看不能点', async () => {
    const verified = { ...row, id: 'b2', status: 'VERIFIED' };
    vi.mocked(api.fetchBoms).mockResolvedValue(page(1, [verified]));
    vi.mocked(api.fetchBomPurchaseProblems).mockResolvedValue({});
    vi.mocked(fetchBomPurchaseFlags).mockResolvedValue({
      b2: [{ bom_line_id: 'line-9', message: '五金件第 1 行「铆钉」：采购说用量不对（采购员）' }]
    });
    await open();
    await flushPromises();
    const notice = wrapper.findAll('.text-danger').find(item => item.text() === '采购标了 1 行')!;
    expect(notice.attributes('title')).toContain('采购说用量不对');
    expect(notice.get('a').attributes('href')).toContain('line=line-9');
    wrapper.unmount();
    auth.denied = ['boms.change_bom'];
    await open();
    await flushPromises();
    expect(
      wrapper
        .findAll('.text-danger')
        .find(item => item.text() === '采购标了 1 行')!
        .find('a')
        .exists()
    ).toBe(false);
    vi.mocked(fetchBomPurchaseFlags).mockResolvedValue({});
  });

  it('新旧产品类别分别传参，切换和重置不残留另一来源', async () => {
    await open();
    const category =
      wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === '产品类别') ??
      wrapper.findAllComponents(ElSelect)[1];
    const choose = async (value: string) => {
      category.vm.$emit('update:modelValue', value);
      category.vm.$emit('change', value);
      await flushPromises();
    };
    await choose('catalog:same-id');
    expect(api.fetchBoms).toHaveBeenLastCalledWith(
      expect.objectContaining({ product_catalog_category_id: 'same-id', product_category_id: undefined })
    );
    await choose('same-id');
    expect(api.fetchBoms).toHaveBeenLastCalledWith(
      expect.objectContaining({ product_catalog_category_id: undefined, product_category_id: 'same-id' })
    );
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(api.fetchBoms).toHaveBeenLastCalledWith(
      expect.objectContaining({ product_catalog_category_id: undefined, product_category_id: undefined })
    );
  });

  it('默认按任务单号倒序，搜索只传任务单号，点表头换顺序，重置恢复', async () => {
    await open();
    expect(api.fetchBoms).toHaveBeenLastCalledWith(expect.objectContaining({ ordering: '-task_number' }));
    await wrapper.get('input[aria-label="搜索生产任务单号"]').setValue('HT-01');
    await button(wrapper, '查询').trigger('click');
    await flushPromises();
    expect(api.fetchBoms).toHaveBeenLastCalledWith(
      expect.objectContaining({ task_number: 'HT-01', ordering: '-task_number', page: 1 })
    );
    expect(vi.mocked(api.fetchBoms).mock.lastCall?.[0]).not.toHaveProperty('q');
    wrapper.findComponent({ name: 'ElTable' }).vm.$emit('sort-change', { prop: 'task_number', order: 'ascending' });
    await flushPromises();
    expect(api.fetchBoms).toHaveBeenLastCalledWith(
      expect.objectContaining({ task_number: 'HT-01', ordering: 'task_number' })
    );
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(api.fetchBoms).toHaveBeenLastCalledWith(
      expect.objectContaining({ task_number: undefined, ordering: '-task_number' })
    );
  });

  it('筛选选项一直没回来也不拖住列表', async () => {
    vi.mocked(api.fetchBomFilterOptions).mockReturnValue(new Promise(() => {}));
    await open();
    expect(wrapper.text()).toContain('BOM-01');
  });

  it('列表失败显示错误，可重新加载', async () => {
    vi.mocked(api.fetchBoms).mockRejectedValueOnce(new Error('列表失败'));
    await open();
    expect(wrapper.text()).toContain('BOM 数据加载失败。');
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('BOM-01');
  });

  it('没有权限时不显示新建、编辑和删除', async () => {
    await open();
    expect(rowActionKeys(wrapper)).toEqual(['preview', 'task-pipes', 'edit', 'delete']);
    wrapper.unmount();
    auth.denied = ['boms.add_bom', 'boms.change_bom', 'boms.delete_bom'];
    await open();
    expect(rowActionKeys(wrapper)).toEqual(['preview', 'task-pipes']);
    expect(wrapper.text()).not.toContain('新建 BOM');
  });

  it('删除先确认，再用最新版本号删除并刷新列表', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({ data: row, etag: 'v3' } as never);
    await open();
    const actions = wrapper.findComponent({ name: 'row-actions' });
    actions.vm.$emit('select', 'delete');
    await flushPromises();
    expect(api.deleteBom).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    actions.vm.$emit('select', 'delete');
    await flushPromises();
    expect(api.deleteBom).toHaveBeenCalledExactlyOnceWith('b1', 'v3');
    expect(api.fetchBoms).toHaveBeenCalledTimes(2);
  });
});
