import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus, { ElMessage, ElRadioGroup, ElSelect } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import MaterialList from './index.vue';

const access = vi.hoisted(() => ({ permissions: null as string[] | null }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7 },
    hasPermission: (code: string) => !access.permissions || access.permissions.includes(code)
  })
}));
vi.mock('@/api/inventory', async importOriginal => {
  const original = await importOriginal<typeof api>();
  return Object.fromEntries(Object.keys(original).map(key => [key, vi.fn()]));
});

const blank = { render: () => null };
const wrappers: Array<ReturnType<typeof mount>> = [];

async function open(url = '/list') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/list', name: 'material-inventory', component: blank },
      { path: '/detail/:stockItemId', name: 'material-inventory-detail', component: blank }
    ]
  });
  await router.push(url);
  const wrapper = mount(MaterialList, { attachTo: document.body, global: { plugins: [ElementPlus, router] } });
  wrappers.push(wrapper);
  await flushPromises();
  const labels = () => wrapper.findAll('thead th').map(cell => cell.text());
  const tab = (text: string) => wrapper.findAll('[role="tab"]').find(item => item.text() === text)!;
  const select = (label: string) =>
    wrapper.findAllComponents(ElSelect).find(item => item.find(`input[aria-label="${label}"]`).exists());
  return { wrapper, router, labels, tab, select };
}

const stockRow = {
  inventory_key: 'k1',
  stock_item_id: 'stock-1',
  part_name: '圆管',
  unit: '支',
  inventory_quantity: '1200.5000',
  warehouse_name: '材料仓',
  zone_name: '一区',
  latest_inbound_date: '2026-12-01',
  inventory_attributes: { thickness: '1.0', length: null }
};

beforeEach(() => {
  vi.resetAllMocks();
  access.permissions = null;
  vi.mocked(api.fetchMaterialFilterOptions).mockResolvedValue({
    warehouses: [
      { id: 'w1', warehouse_number: '1', warehouse_name: '原料仓', warehouse_type: 'MATERIAL' },
      { id: 'w2', warehouse_number: '2', warehouse_name: '半成品仓', warehouse_type: 'SEMI_FINISHED' }
    ],
    zones: [
      { id: 'z1', warehouse: 'w1', zone_name: '原料区' },
      { id: 'z2', warehouse: 'w2', zone_name: '半成品区' }
    ],
    sections: [],
    bom_sections: {
      RAW: [
        {
          key: 'TUBE',
          label: '管材',
          fields: [
            { key: 'thickness', label: '厚度' },
            { key: 'length', label: '单根长度' }
          ]
        },
        {
          key: 'FABRIC',
          label: '面料',
          fields: [
            { key: 'width', label: '门幅' },
            { key: 'gram_weight', label: '克重' }
          ]
        },
        { key: 'HARDWARE', label: '五金', fields: [] }
      ],
      SEMI: [
        { key: 'TUBE', label: '管材', fields: [{ key: 'cutting_length_mm', label: '切割长度（mm）' }] },
        { key: 'FABRIC_SEMI', label: '裁片', fields: [{ key: 'pieces_per_set', label: '每套片数' }] },
        { key: 'SEWN_PART', label: '部位半成品', fields: [{ key: 'size', label: '加工后尺寸' }] }
      ]
    }
  });
  vi.mocked(api.fetchMaterialInventory).mockResolvedValue({ count: 0, results: [] });
});
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()));

it('只加载筛选选项，空列表可独立完成', async () => {
  const { wrapper } = await open();
  expect((wrapper.vm as unknown as { loading: boolean }).loading).toBe(false);
  expect(api.fetchMaterialFilterOptions).toHaveBeenCalledTimes(1);
  expect(api.fetchMaterialInventoryOptions).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain('当前分区暂无库存');
});

it('没有入库查看权限时不查询，只提示联系管理员', async () => {
  access.permissions = [];
  const { wrapper } = await open();
  expect(wrapper.text()).toContain('无权查看材料库存');
  expect(api.fetchMaterialInventory).not.toHaveBeenCalled();
  expect(api.fetchMaterialFilterOptions).not.toHaveBeenCalled();
});

it('页面只有配置入口，没有材料入库、收发记录和刷新；没有仓库权限时不显示配置', async () => {
  const { wrapper } = await open();
  const texts = wrapper.findAll('button').map(item => item.text());
  expect(texts).toContain('配置');
  for (const text of ['材料入库', '收发记录', '刷新']) expect(texts).not.toContain(text);
  access.permissions = ['inventory.view_materialinbound'];
  const limited = await open();
  expect(limited.wrapper.findAll('button').map(item => item.text())).not.toContain('配置');
});

it('旧响应和卸载后的响应失效', async () => {
  const { wrapper } = await open();
  const vm = wrapper.vm as unknown as { load: () => Promise<void>; total: number; loading: boolean };
  const { load } = (wrapper.vm as any).list as typeof vm;
  let finish!: (value: never) => void;
  const late = () =>
    new Promise<never>(resolve => {
      finish = resolve;
    });
  vi.mocked(api.fetchMaterialInventory).mockReturnValueOnce(late());
  const pending = load();
  vi.mocked(api.fetchMaterialInventory).mockResolvedValueOnce({ count: 2, results: [] });
  await load();
  finish({ count: 1, results: [] } as never);
  await pending;
  expect(vm.total).toBe(2);
  expect(vm.loading).toBe(false);
  vi.mocked(api.fetchMaterialInventory).mockReturnValueOnce(late());
  const last = load();
  wrapper.unmount();
  finish({ count: 3, results: [] } as never);
  await last;
  expect(vm.total).toBe(2);
});

it('按 BOM 分区切换数据和属性列', async () => {
  const { wrapper, labels, tab } = await open();
  expect(wrapper.get('h1').text()).toBe('材料汇总');
  expect(wrapper.findAll('[role="tab"]').map(item => item.text())).toEqual(['管材', '面料', '五金']);
  expect(tab('管材').attributes('aria-selected')).toBe('true');
  expect(api.fetchMaterialInventory).toHaveBeenLastCalledWith(
    expect.objectContaining({ stock_kind: 'RAW', bom_section: 'TUBE', page: 1 })
  );
  expect(labels()).toEqual(expect.arrayContaining(['厚度', '单根长度']));
  await tab('面料').trigger('click');
  await flushPromises();
  expect(tab('面料').attributes('aria-selected')).toBe('true');
  expect(api.fetchMaterialInventory).toHaveBeenLastCalledWith(
    expect.objectContaining({ stock_kind: 'RAW', bom_section: 'FABRIC', page: 1 })
  );
  expect(labels()).toEqual(expect.arrayContaining(['门幅', '克重']));
  for (const label of ['厚度', '材料分类', 'BOM 分区', '入库批次']) expect(labels()).not.toContain(label);
});

it('半成品分三个页签，喷塑筛选只作用于管材并在切出时清空', async () => {
  const { wrapper, labels, tab, select } = await open('/list?stock_kind=SEMI');
  expect(api.fetchMaterialInventory).toHaveBeenCalledWith(
    expect.objectContaining({ stock_kind: 'SEMI', bom_section: 'TUBE', processing_status: undefined })
  );
  expect(wrapper.findAll('[role="tab"]').map(item => item.text())).toEqual(['管材', '裁片', '部位半成品']);
  expect(labels()).toContain('加工状态');
  const coating = wrapper.getComponent<typeof ElSelect>('.coating-filter');
  coating.vm.$emit('update:modelValue', 'POWDER_COATING');
  coating.vm.$emit('change', 'POWDER_COATING');
  await flushPromises();
  expect(api.fetchMaterialInventory).toHaveBeenLastCalledWith(
    expect.objectContaining({ bom_section: 'TUBE', processing_status: 'POWDER_COATING' })
  );
  for (const [text, section] of [
    ['裁片', 'FABRIC_SEMI'],
    ['部位半成品', 'SEWN_PART']
  ] as const) {
    await tab(text).trigger('click');
    await flushPromises();
    expect(select('喷塑状态')).toBeUndefined();
    expect(api.fetchMaterialInventory).toHaveBeenLastCalledWith(
      expect.objectContaining({ stock_kind: 'SEMI', bom_section: section, processing_status: undefined })
    );
  }
  await tab('管材').trigger('click');
  await flushPromises();
  expect(select('喷塑状态')!.props('modelValue')).toBe('');
  expect(api.fetchMaterialInventory).toHaveBeenLastCalledWith(
    expect.objectContaining({ bom_section: 'TUBE', processing_status: undefined })
  );
  const texts = wrapper.findAll('button').map(item => item.text());
  for (const text of ['喷塑入库', '入库记录']) expect(texts).not.toContain(text);
});

it('切换原材料、半成品时写入地址栏，清空仓库条件并保留关键字', async () => {
  const { wrapper, router, select, tab } = await open();
  await wrapper.get('input[aria-label="搜索原料名称、规格、拼音或首字母"]').setValue('圆管');
  await tab('面料').trigger('click');
  const warehouse = select('材料仓')!;
  expect(warehouse.findAllComponents({ name: 'ElOption' }).map(item => item.props('label'))).toEqual(['原料仓']);
  warehouse.vm.$emit('update:modelValue', 'w1');
  warehouse.vm.$emit('change', 'w1');
  await flushPromises();
  expect(api.fetchMaterialInventory).toHaveBeenLastCalledWith(
    expect.objectContaining({ warehouse_id: 'w1', zone_id: undefined, q: '圆管' })
  );
  wrapper.getComponent(ElRadioGroup).vm.$emit('update:modelValue', 'SEMI');
  await flushPromises();
  expect(router.currentRoute.value.query).toEqual({ stock_kind: 'SEMI', q: '圆管' });
  expect(api.fetchMaterialInventory).toHaveBeenLastCalledWith(
    expect.objectContaining({ stock_kind: 'SEMI', bom_section: 'TUBE', q: '圆管', warehouse_id: undefined, page: 1 })
  );
  wrapper.getComponent(ElRadioGroup).vm.$emit('update:modelValue', 'RAW');
  await flushPromises();
  expect(router.currentRoute.value.query).toEqual({ q: '圆管' });
});

it('原材料带参数进入采购、领用追溯；缺少原料标识时只提示', async () => {
  const warning = vi.spyOn(ElMessage, 'warning').mockReturnValue({ close: vi.fn() });
  vi.mocked(api.fetchMaterialInventory).mockResolvedValue({
    count: 2,
    results: [
      { ...stockRow, material_catalog_id: 'cat', identity_key: 'identity' },
      { ...stockRow, inventory_key: 'k2', stock_item_id: '' }
    ] as never
  });
  const { wrapper, router } = await open();
  expect(wrapper.text()).toContain('1,200.5 支');
  const actions = (key: string) => wrapper.findAll(`[data-action="${key}"]`);
  await actions('issues')[1]!.trigger('click');
  expect(warning).toHaveBeenCalledWith('该库存行缺少稳定原料标识，暂不能查看订单追溯。');
  await actions('purchases')[0]!.trigger('click');
  await flushPromises();
  expect(router.currentRoute.value.fullPath).toBe('/detail/stock-1?tab=purchases&identity_key=identity');
});

it('半成品只有关联了品名资料的行可以查看库存详情', async () => {
  vi.mocked(api.fetchMaterialInventory).mockResolvedValue({
    count: 2,
    results: [
      { ...stockRow, material_catalog_id: 'cat', identity_key: 'i' },
      { ...stockRow, inventory_key: 'k2' }
    ] as never
  });
  const { wrapper, labels } = await open('/list?stock_kind=SEMI');
  expect(labels()).toEqual(expect.arrayContaining(['生产单号', '产品', '库存详情']));
  expect(wrapper.findAll('[data-action="purchases"]')).toHaveLength(1);
  expect(wrapper.findAll('[data-action="issues"]')).toHaveLength(0);
});

it('五金缺少实重时明确显示重量待核对', async () => {
  const { wrapper, labels, tab } = await open();
  vi.mocked(api.fetchMaterialInventory).mockResolvedValue({
    count: 2,
    results: [
      { ...stockRow, measurement_kind: 'HARDWARE_WEIGHT', weight_quantity: null },
      { ...stockRow, inventory_key: 'k2', measurement_kind: 'HARDWARE_WEIGHT', weight_quantity: '3.9000' }
    ] as never
  });
  await tab('五金').trigger('click');
  await flushPromises();
  expect(labels()).toContain('重量（kg）');
  const rows = wrapper.findAll('tbody tr');
  expect(rows[0]!.text()).toContain('重量待核对');
  expect(rows[1]!.text()).toContain('3.9');
});
