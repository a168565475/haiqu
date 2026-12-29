import { flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import type { DirectReceivingLine } from '@/types/inventory';
import { gatherAlike } from './merged-lines';
import type { ReceivingLine } from './receiving-line';
import { formState, headerTexts, mountInboundForm } from './spec-support';

vi.mock('vue-router', () => ({
  useRoute: () => ({ name: 'material-purchase-direct-inbound', params: { taskId: 'task' }, query: {} }),
  useRouter: () => ({ push: vi.fn() })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7 },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    hasPermission: () => true
  })
}));
vi.mock('@/api/inventory', () => ({
  fetchDeliveryLines: vi.fn(),
  createDelivery: vi.fn(),
  moveDeliveryPlace: vi.fn(),
  fetchMaterialReceivingOptions: vi.fn(),
  fetchEligibleMaterialPurchaseOrders: vi.fn(),
  fetchEligibleMaterialLinesWithVersion: vi.fn(),
  createMaterialReceiving: vi.fn(),
  createSampleMaterialReceiving: vi.fn()
}));

const sections: Record<string, string> = { TUBE: '管材', PLASTIC: '塑料件', FABRIC: '面料' };
/** 一行材料；到了多少决定排在没到齐还是已到齐里 */
function part(id: string, section: string, attributes: Record<string, string>, extra: Record<string, unknown> = {}) {
  const { supplier = 's1', received = '0', name = id, ...rest } = extra;
  return {
    id,
    part_name: name,
    category: sections[section],
    material_section: section,
    material_section_display: sections[section],
    material_selection_snapshot: { schema_version: 1, category_key: section, name, unit_name: '个', attributes },
    unit: '个',
    demand_quantity: '100',
    purchased_quantity: '100',
    received_quantity: received,
    suggested_supplier_category: 'PACKAGING',
    supplier_id: null,
    suggested_warehouse_id: 'wh',
    line_number: 1,
    section_title: '',
    section_type: '',
    material: '',
    raw_material: '',
    supplier_name: '',
    specification: '',
    pinyin_search: '',
    supplier_totals: [
      {
        supplier_id: supplier,
        supplier_name: supplier,
        purchased_quantity: '100',
        received_quantity: received,
        remaining_quantity: String(100 - Number(received))
      }
    ],
    ...rest
  } as unknown as DirectReceivingLine;
}
async function open(lines: DirectReceivingLine[]) {
  vi.mocked(api.fetchDeliveryLines).mockResolvedValue({
    etag: '"v1"',
    data: {
      task_number: 'SC-001',
      order_number: '',
      inbounds: [],
      lines,
      warnings: [],
      suppliers: ['s1', 's2'].map(id => ({ id, supplier_name: id, supplier_categories: ['PACKAGING'] })),
      pending_suppliers: []
    }
  });
  const wrapper = mountInboundForm();
  await flushPromises();
  const vm = formState(wrapper);
  /** 每一行里某一列占几行；并进上面那格的写 0 */
  const spans = (label: string) => {
    const column = headerTexts(wrapper).indexOf(label);
    const width = headerTexts(wrapper).length;
    const covered = Array.from({ length: width }, () => 0);
    return wrapper.findAll('tbody tr').map(row => {
      const cells = row.findAll('td');
      let next = 0;
      let found = 0;
      for (let index = 0; index < width; index += 1) {
        if (covered[index]) covered[index] -= 1;
        else {
          const size = Number(cells[next]!.attributes('rowspan') ?? 1);
          next += 1;
          covered[index] = size - 1;
          if (index === column) found = size;
        }
      }
      expect(next).toBe(cells.length);
      return found;
    });
  };
  return { wrapper, vm, spans, names: () => vm.rows.map(row => row.line.id) };
}

describe('收货表一样的内容合成一格', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
      warehouses: [{ id: 'wh', warehouse_number: 'WH', warehouse_name: '材料仓' }],
      zones: [{ id: 'zone', warehouse: 'wh', zone_name: '库区' }]
    });
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('截面形状在品名后面，规格和采购单写得一样，管材规格带厚度', async () => {
    const { wrapper } = await open([
      part('一', 'TUBE', { color: '黑', shape: '圆管', material: '铁', thickness: '0.7', section_size: '16' })
    ]);
    expect(headerTexts(wrapper).slice(2, 8)).toEqual(['物料信息', '截面形状', '材质', '规格', '颜色', '供应商']);
    const texts = wrapper.findAll('tbody td').map(cell => cell.text());
    expect(texts.slice(2, 7)).toEqual(['一', '圆管', '铁', '16*0.7', '黑']);
    wrapper.unmount();
  });

  it('一样的料排到一起，跟着最先出现的那一样，写法先后不同也算一样', () => {
    const lines = [
      part('a', 'TUBE', { material: '铁', section_size: '16', thickness: '1' }),
      part('b', 'TUBE', { material: '铝', section_size: '16' }),
      part('c', 'TUBE', { material: '铁', section_size: '19' }),
      part('d', 'TUBE', { thickness: '1', section_size: '16', material: '铁' })
    ] as unknown as ReceivingLine[];
    expect(gatherAlike(lines).map(line => line.id)).toEqual(['a', 'd', 'c', 'b']);
  });

  it('管材合材质和颜色，规格一样也不合；没到齐的排在前面', async () => {
    const tube = (id: string, material: string, size: string, extra = {}) =>
      part(id, 'TUBE', { color: '黑', material, section_size: size }, extra);
    const { wrapper, spans, names } = await open([
      tube('到齐的', '铁', '16', { received: '100' }),
      tube('一', '铁', '16'),
      tube('二', '铝', '16'),
      tube('三', '铁', '16')
    ]);
    expect(names()).toEqual(['一', '三', '二', '到齐的']);
    expect(headerTexts(wrapper).slice(3, 7)).toEqual(['材质', '规格', '颜色', '供应商']);
    expect(spans('材质')).toEqual([2, 0, 1, 1]);
    expect(spans('规格')).toEqual([1, 1, 1, 1]);
    expect(spans('颜色')).toEqual([4, 0, 0, 0]);
    expect(spans('存放位置')).toEqual([4, 0, 0, 0]);
    expect(spans('本次到货数量')).toEqual([1, 1, 1, 1]);
    expect(wrapper.findAll('.right-brace')).toHaveLength(3);
    wrapper.unmount();
  });

  it('塑料件合规格不合材质；没写的不算一样', async () => {
    const { wrapper, spans } = await open([
      part('一', 'PLASTIC', { material: 'PP', specification: '20' }),
      part('二', 'PLASTIC', { material: 'PP', specification: '20' }),
      part('三', 'PLASTIC', { material: 'PP' }),
      part('四', 'PLASTIC', { material: 'PP' })
    ]);
    expect(spans('规格')).toEqual([2, 0, 1, 1]);
    expect(spans('材质')).toEqual([1, 1, 1, 1]);
    wrapper.unmount();
  });

  it('面料连品名都合，左边分开了右边一样也不合，颜色各写各的', async () => {
    const cloth = (id: string, material: string, width: string, color: string) =>
      part(id, 'FABRIC', { material, width, color }, { name: '布料' });
    const { wrapper, spans } = await open([
      cloth('一', 'PE', '1.6', '红'),
      cloth('二', 'PE', '1.5', '红'),
      cloth('三', '涤纶', '1.5', '红'),
      cloth('四', 'PE', '1.6', '蓝')
    ]);
    expect(spans('物料信息')).toEqual([4, 0, 0, 0]);
    expect(spans('材质')).toEqual([3, 0, 0, 1]);
    expect(spans('规格')).toEqual([2, 0, 1, 1]);
    expect(spans('颜色')).toEqual([1, 1, 1, 1]);
    wrapper.unmount();
  });

  it('供应商整个分类都一样才合，改一次都改；分开选以后各选各的，有一样不同就不合', async () => {
    const { wrapper, vm, spans } = await open([
      part('一', 'PLASTIC', { material: 'PP' }),
      part('二', 'PLASTIC', { material: 'PE' }),
      part('三', 'PLASTIC', { material: 'PVC' })
    ]);
    expect(spans('供应商')).toEqual([3, 0, 0]);
    const select = () => wrapper.findAllComponents({ name: 'SupplierSelect' })[0]!;
    select().vm.$emit('update:modelValue', 's2');
    await flushPromises();
    expect(vm.rows.map(row => row.supplierId)).toEqual(['s2', 's2', 's2']);
    expect(spans('供应商')).toEqual([3, 0, 0]);
    await wrapper.get('[aria-label="这 3 行分开选供应商"]').trigger('click');
    expect(spans('供应商')).toEqual([1, 1, 1]);
    select().vm.$emit('update:modelValue', 's1');
    await flushPromises();
    expect(vm.rows.map(row => row.supplierId)).toEqual(['s1', 's2', 's2']);
    wrapper.unmount();
  });

  it('有一样是别家的，整个分类的供应商都不合', async () => {
    const { wrapper, spans } = await open([
      part('一', 'PLASTIC', { material: 'PP' }),
      part('二', 'PLASTIC', { material: 'PP' }),
      part('三', 'PLASTIC', { material: 'PP' }, { supplier: 's2' })
    ]);
    expect(spans('供应商')).toEqual([1, 1, 1]);
    expect(wrapper.find('[aria-label$="分开选供应商"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it('规格里没写出来的属性不一样，也不合成一格', async () => {
    const cloth = (id: string, thickness: string) =>
      part(id, 'FABRIC', { material: 'EVA', width: '1.5', specification: '1.5', thickness }, { name: '布料' });
    const { wrapper, spans } = await open([cloth('一', '3'), cloth('二', '5'), cloth('三', '3')]);
    expect(spans('材质')).toEqual([3, 0, 0]);
    expect(spans('规格')).toEqual([2, 0, 1]);
    wrapper.unmount();
  });

  it('存放位置都一样就合成一格，改一次都改；没选位置的自己占一格，分开选以后各改各的', async () => {
    vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
      warehouses: [{ id: 'wh', warehouse_number: 'WH', warehouse_name: '材料仓' }],
      zones: ['三楼', '四楼'].map(name => ({ id: name, warehouse: 'wh', zone_name: name }))
    });
    const placed = { suggested_zone_id: '三楼' };
    const { wrapper, vm, spans } = await open([
      part('一', 'PLASTIC', { material: 'PP' }, placed),
      part('二', 'PLASTIC', { material: 'PE' }, placed),
      part('三', 'PLASTIC', { material: 'PVC' })
    ]);
    expect(spans('存放位置')).toEqual([2, 0, 1]);
    await vm.changePlace(vm.rows.slice(0, 2), '四楼');
    await flushPromises();
    expect(vm.rows.map(row => row.zoneId)).toEqual(['四楼', '四楼', '']);
    await wrapper.get('[aria-label="这 2 行分开选位置"]').trigger('click');
    expect(spans('存放位置')).toEqual([1, 1, 1]);
    await vm.changePlace([vm.rows[1]!], '三楼');
    await flushPromises();
    expect(vm.rows.map(row => row.zoneId)).toEqual(['四楼', '三楼', '']);
    expect(spans('存放位置')).toEqual([1, 1, 1]);
    wrapper.unmount();
  });
});
