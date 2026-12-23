import { type VueWrapper, flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MaterialCatalogDraft } from '@/types/materialCatalog';
import MaterialCatalogSelect from '@/components/products/MaterialCatalogSelect.vue';
import RawMaterialManagementView from '../RawMaterialManagementView.vue';

const auth = vi.hoisted(() => ({ permissions: new Set<string>() }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { is_superuser: false }, hasPermission: (key: string) => auth.permissions.has(key) })
}));
const api = vi.hoisted(() => ({
  fetchMaterialCatalogOptions: vi.fn(),
  fetchMaterialCatalogs: vi.fn(),
  fetchMaterialCatalog: vi.fn(),
  fetchPublicMaterialOptions: vi.fn(),
  createMaterialCatalog: vi.fn(),
  saveMaterialCatalog: vi.fn()
}));
vi.mock('@/api/materialCatalog', async original => ({ ...(await original<object>()), ...api }));

const fields = [
  { key: 'material', label: '材质', kind: 'text' },
  { key: 'color', label: '颜色', kind: 'text' },
  { key: 'shape', label: '截面形状', kind: 'shape' },
  { key: 'section_size', label: '规格', kind: 'dimension' },
  { key: 'thickness', label: '厚度', kind: 'text' },
  { key: 'length', label: '长度', kind: 'text' },
  { key: 'unit', label: '可用单位', kind: 'unit' }
];
const definitions = {
  categories: [
    { key: 'TUBE', label: '管材', templates: [{ key: 'TUBE', label: '管材', supports_spray: true, fields }] },
    {
      key: 'PACKAGING',
      label: '包材',
      templates: [
        {
          key: 'CARTON',
          label: '纸箱',
          supports_spray: false,
          fields: [{ key: 'layers', label: '层数', kind: 'text' }]
        },
        {
          key: 'BAG',
          label: '塑料袋',
          supports_spray: false,
          fields: [{ key: 'bag_type', label: '袋型/封口方式', kind: 'text' }]
        }
      ]
    }
  ],
  spray_fields: [
    { key: 'color', label: '颜色', kind: 'text' },
    { key: 'length', label: '长度', kind: 'text' },
    { key: 'unit', label: '可用单位', kind: 'unit' }
  ],
  warehouses: [
    { id: 'wh-base', warehouse_number: 'RAW', warehouse_name: '原料仓', warehouse_type: 'MATERIAL' },
    { id: 'wh-semi', warehouse_number: 'SEMI', warehouse_name: '半成品仓', warehouse_type: 'SEMI_FINISHED' }
  ],
  units: [
    { id: 'unit-root', unit_name: '根' },
    { id: 'unit-kg', unit_name: '公斤' }
  ]
};
function detail(id = 'a', name = '铁管') {
  return {
    id,
    name,
    base_warehouse_id: null as string | null,
    semi_warehouse_id: null as string | null,
    category_key: 'TUBE',
    template_key: 'TUBE',
    spray_enabled: false,
    updated_at: '2026-10-16T00:00:00Z',
    values: [
      { id: `${id}-color`, scope: 'BASE', field_key: 'color', value: '无颜色', parent_id: null },
      { id: `${id}-round`, scope: 'BASE', field_key: 'shape', value: '圆管', parent_id: null },
      { id: `${id}-square`, scope: 'BASE', field_key: 'shape', value: '方管', parent_id: null },
      { id: `${id}-diameter`, scope: 'BASE', field_key: 'section_size', value: 'Φ16', parent_id: `${id}-round` }
    ],
    units: [{ id: `${id}-unit`, scope: 'BASE', unit_id: 'unit-root', unit_name: '根' }]
  };
}
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((done, fail) => {
    resolve = done;
    reject = fail;
  });
  return { promise, resolve, reject };
}
let wrapper: VueWrapper;
const row = (field: string, scope = 'BASE', parent = '') => wrapper.get(`[data-field="${scope}:${field}:${parent}"]`);
async function open() {
  wrapper = mount(RawMaterialManagementView);
  await flushPromises();
}

const meta = (total: number) => ({ page: 1, page_size: 50, total, total_pages: total ? 1 : 0 });
const save = async () => {
  await wrapper.get('[data-testid="save-catalog"]').trigger('click');
  await flushPromises();
};
const lastDraft = () => api.saveMaterialCatalog.mock.lastCall![1] as MaterialCatalogDraft;

function respondToSave(catalog: ReturnType<typeof detail>) {
  api.saveMaterialCatalog.mockImplementation(async (_id: string, payload: MaterialCatalogDraft) => ({
    data: { ...catalog, ...payload },
    etag: '"saved-2"'
  }));
}

beforeEach(() => {
  vi.resetAllMocks();
  auth.permissions = new Set(['view', 'add', 'change'].map(action => `material_catalog.${action}_materialcatalog`));
  api.fetchMaterialCatalogOptions.mockResolvedValue(definitions);
  api.fetchMaterialCatalogs.mockResolvedValue({ data: [detail(), detail('b', '扶手管')], meta: meta(2) });
  api.fetchMaterialCatalog.mockImplementation(async (id: string) => ({
    data: detail(id, id === 'a' ? '铁管' : '扶手管'),
    etag: `"${id}-1"`
  }));
  api.fetchPublicMaterialOptions.mockImplementation(async query => ({ ...query, fields: [], values: [], units: [] }));
  respondToSave(detail());
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('BOM 的品名维护窗口（仍用旧共用文件）', () => {
  it('从 BOM 打开当前品名，列表第一页未包含时也直接读取并选中', async () => {
    const list = deferred<{ data: ReturnType<typeof detail>[]; meta: ReturnType<typeof meta> }>();
    api.fetchMaterialCatalogs.mockReturnValueOnce(list.promise);
    wrapper = mount(RawMaterialManagementView, {
      props: { fixedCategory: 'TUBE', initialCatalogId: 'b', initialCatalogName: '铁管', fromBom: true }
    });
    await flushPromises();
    expect(api.fetchMaterialCatalog.mock.calls).toEqual([['b']]);
    expect(wrapper.get('main').attributes('data-catalog-id')).toBe('b');
    list.resolve({ data: [detail()], meta: { ...meta(51), total_pages: 2 } });
    await flushPromises();
    expect(wrapper.get('button[data-catalog-id="b"]').attributes('aria-current')).toBe('true');
    expect(wrapper.get('button[data-catalog-id="a"]').attributes('aria-current')).toBeUndefined();
    expect(api.fetchMaterialCatalog.mock.calls).toEqual([['b']]);
  });

  it('从 BOM 打开时没有当前品名，允许自己选，独立入口仍默认打开第一项', async () => {
    wrapper = mount(RawMaterialManagementView, { props: { fixedCategory: 'TUBE', fromBom: true } });
    await flushPromises();
    expect(api.fetchMaterialCatalog).not.toHaveBeenCalled();
    expect(wrapper.find('[data-testid="save-catalog"]').exists()).toBe(false);
    await wrapper.get('button[data-catalog-id="b"]').trigger('click');
    await flushPromises();
    expect(wrapper.get('main').attributes('data-catalog-id')).toBe('b');
    wrapper.unmount();
    await open();
    expect(wrapper.get('main').attributes('data-catalog-id')).toBe('a');
  });

  it('BOM 指定的品名属于其他分区时不打开其他档案，仍可手动选择', async () => {
    api.fetchMaterialCatalog.mockResolvedValueOnce({
      data: { ...detail('b'), category_key: 'PACKAGING' },
      etag: '"b"'
    });
    wrapper = mount(RawMaterialManagementView, {
      props: { fixedCategory: 'TUBE', initialCatalogId: 'b', initialCatalogName: '铁管', fromBom: true }
    });
    await flushPromises();
    expect(wrapper.get('main [role="alert"]').text()).toContain('当前分区');
    expect(wrapper.find('[data-testid="save-catalog"]').exists()).toBe(false);
    expect(api.fetchMaterialCatalog.mock.calls).toEqual([['b']]);
    await wrapper.get('button[data-catalog-id="a"]').trigger('click');
    await flushPromises();
    expect(wrapper.get('main').attributes('data-catalog-id')).toBe('a');
  });

  it('旧 BOM 没有档案 ID 时按同分区的完整品名定位，搜索有后续页', async () => {
    const target = detail('b', '扶手管');
    const matches = [[detail('similar', '前扶手管')], [target]];
    api.fetchMaterialCatalogs.mockImplementation(async query => ({
      data: query.q ? matches[query.page - 1] : [detail()],
      meta: { ...meta(60), total_pages: 2 }
    }));
    wrapper = mount(RawMaterialManagementView, {
      props: { fixedCategory: 'TUBE', fromBom: true, initialCatalogName: '扶手管' }
    });
    await flushPromises();
    expect(api.fetchMaterialCatalogs).toHaveBeenCalledWith(
      expect.objectContaining({ category: 'TUBE', q: '扶手管', page: 2 })
    );
    expect(api.fetchMaterialCatalog.mock.calls).toEqual([['b']]);
    expect(wrapper.get('button[data-catalog-id="b"]').attributes('aria-current')).toBe('true');
  });

  it('旧 BOM 仅有相似名或别的分区同名时保留分区列表待选', async () => {
    api.fetchMaterialCatalogs.mockImplementation(async query => ({
      data: !query.q ? [detail()] : [detail('a', '左扶手管'), { ...detail('p', '扶手'), category_key: 'PACKAGING' }],
      meta: { ...meta(70), total_pages: query.q ? 1 : 2 }
    }));
    wrapper = mount(RawMaterialManagementView, {
      props: { fixedCategory: 'TUBE', fromBom: true, initialCatalogName: '扶手' }
    });
    await flushPromises();
    expect(api.fetchMaterialCatalog).not.toHaveBeenCalled();
    expect(wrapper.find('button[data-catalog-id="a"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="save-catalog"]').exists()).toBe(false);
  });

  it('BOM 单位建议只列当前品名持有的单位，允许输入新单位', async () => {
    wrapper = mount(RawMaterialManagementView, {
      props: { fixedCategory: 'TUBE', fromBom: true, initialCatalogId: 'a' }
    });
    await flushPromises();
    expect(api.fetchMaterialCatalogOptions).toHaveBeenCalledWith(false);
    await row('unit').get('[data-action="add"]').trigger('click');
    const select = row('unit').getComponent(MaterialCatalogSelect);
    expect(select.props('options')).toEqual([{ value: '根', label: '根' }]);
    await select.setValue('捆');
    await save();
    expect(lastDraft().units).toContainEqual(expect.objectContaining({ unit_name: '捆' }));
  });
});
