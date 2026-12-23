import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import MaterialDialog from './modules/material-dialog.vue';
import RawMaterialListPage from './index.vue';

const fixtures = vi.hoisted(() => ({
  granted: new Set<string>(),
  row: {
    id: 'raw-1',
    item_type: 'MATERIAL',
    item_type_label: '材料',
    category: 'category-package',
    category_name: '包材',
    material_name: '12号半盖纸箱',
    specification: '87×23×30.5',
    unit: 'unit-pcs',
    unit_code: 'PCS',
    unit_name: 'PCS',
    color: null,
    color_name: '/',
    color_label: '/',
    has_legacy_color: true,
    material: '/',
    is_packaging_auxiliary: false,
    box_shape: 'HALF_COVER',
    box_shape_label: '半盖',
    notes: '',
    warehouse_number: 'CK04',
    warehouse_name: '包材仓',
    diameter: '/',
    length: '/',
    width: '/',
    thickness: '/',
    model_number: '/',
    weight_kg: '',
    flow_unit: '',
    number_value: '87',
    source_unique_check: '',
    source_row_number: 3,
    created_at: '2026-08-31T00:00:00Z',
    updated_at: '2026-08-31T00:00:00Z',
    archived_at: null
  }
}));

vi.mock('vue-router', () => {
  const route = { path: '/raw-materials', meta: {}, query: {}, hash: '' };
  return { useRoute: () => route, useRouter: () => ({ currentRoute: { value: route }, replace: vi.fn() }) };
});

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (permission: string) => fixtures.granted.has(permission)
  })
}));

const apiMocks = vi.hoisted(() => ({
  fetchRawMaterialOptions: vi.fn(),
  fetchRawMaterials: vi.fn()
}));

vi.mock('@/api/rawMaterials', () => ({
  fetchRawMaterialOptions: apiMocks.fetchRawMaterialOptions,
  fetchRawMaterials: apiMocks.fetchRawMaterials
}));

const mountView = () =>
  mount(RawMaterialListPage, {
    global: {
      plugins: [ElementPlus],
      stubs: { MaterialDialog: true }
    }
  });

describe('原料信息列表', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
    fixtures.granted.clear();
    fixtures.granted.add('products.view_rawmaterialinformation');
    fixtures.granted.add('products.add_rawmaterialinformation');
    fixtures.granted.add('products.change_rawmaterialinformation');
    apiMocks.fetchRawMaterialOptions.mockReset().mockResolvedValue({
      item_types: [],
      categories: [],
      units: [],
      colors: [],
      warehouses: [],
      box_shapes: []
    });
    apiMocks.fetchRawMaterials.mockReset().mockResolvedValue({
      data: [fixtures.row],
      meta: { page: 1, page_size: 50, total: 368, total_pages: 8 }
    });
  });

  it('按验收口径显示 50 条分页、类型标签和组合仓库', async () => {
    const wrapper = mountView();
    await flushPromises();

    expect(apiMocks.fetchRawMaterials).toHaveBeenCalledWith(
      expect.objectContaining({
        page: 1,
        page_size: 50,
        ordering: 'material_name'
      })
    );
    expect(wrapper.text()).toContain('368 条');
    expect(wrapper.text()).not.toContain('品号');
    expect(wrapper.text()).not.toContain('CK04');
    expect(wrapper.text()).toContain('包材仓');
    expect(wrapper.find('.status-tag').text()).toBe('材料');
    expect(wrapper.text()).toContain('包材');
    expect(wrapper.text()).toContain('无颜色（/）');
  });

  it('新增与编辑窗口关闭后重开保留正确记录', async () => {
    const wrapper = mountView();
    await flushPromises();
    const dialog = wrapper.findComponent(MaterialDialog);
    expect(dialog.props('modelValue')).toBe(false);
    await wrapper.find('[data-action="create"]').trigger('click');
    expect(dialog.props('modelValue')).toBe(true);
    expect(dialog.props('recordId')).toBeUndefined();
    dialog.vm.$emit('update:modelValue', false);
    await flushPromises();
    await wrapper.find('[data-action="edit"]').trigger('click');
    expect(dialog.props('modelValue')).toBe(true);
    expect(dialog.props('recordId')).toBe('raw-1');
    wrapper.unmount();
  });

  it('所有可排序列都把升降序传给后端', async () => {
    const wrapper = mountView();
    await flushPromises();
    const table = wrapper.findComponent({ name: 'ElTable' });
    const keys = [
      'item_type',
      'category_name',
      'material_name',
      'specification',
      'unit_name',
      'color_name',
      'warehouse',
      'is_packaging_auxiliary',
      'box_shape'
    ] as const;

    for (const key of keys) {
      table.vm.$emit('sort-change', { prop: key, order: 'ascending' });
      await flushPromises();
      expect(apiMocks.fetchRawMaterials).toHaveBeenLastCalledWith(expect.objectContaining({ ordering: key }));
      table.vm.$emit('sort-change', { prop: key, order: 'descending' });
      await flushPromises();
      expect(apiMocks.fetchRawMaterials).toHaveBeenLastCalledWith(expect.objectContaining({ ordering: `-${key}` }));
    }
  });

  it('工具栏排序同步原料表头箭头', async () => {
    const wrapper = mountView();
    await flushPromises();
    const toolbar = wrapper
      .findAllComponents({ name: 'ElSelect' })
      .find(select => select.attributes('aria-label') === '原料排序' || select.props('ariaLabel') === '原料排序')!;

    toolbar.vm.$emit('update:modelValue', '-material_name');
    await flushPromises();
    expect(apiMocks.fetchRawMaterials).toHaveBeenLastCalledWith(
      expect.objectContaining({ ordering: '-material_name' })
    );
    expect(wrapper.get('th.descending').text()).toBe('品名');
  });

  it('没有查看权限时不请求列表和选项', async () => {
    fixtures.granted.clear();
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.text()).toContain('无权查看原料信息');
    expect(apiMocks.fetchRawMaterialOptions).not.toHaveBeenCalled();
    expect(apiMocks.fetchRawMaterials).not.toHaveBeenCalled();
  });
});
