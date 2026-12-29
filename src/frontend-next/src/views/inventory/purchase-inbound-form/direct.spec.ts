import { flushPromises } from '@vue/test-utils';
import { ElCheckbox, ElInput, ElMessage, ElMessageBox } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import type { DeliveryDetails, DirectReceivingLine } from '@/types/inventory';
import { factTexts, formState, headerTexts, mountInboundForm } from './spec-support';

const route = vi.hoisted(() => ({
  name: 'material-purchase-direct-inbound',
  params: { taskId: 'task' },
  query: {}
}));
const push = vi.hoisted(() => vi.fn());
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push }) }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7 },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    hasPermission: (permission: string) => permission === 'inventory.receive_material'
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

type Totals = DirectReceivingLine['supplier_totals'][number];
const ordered = (supplierId: string, purchased: string, received: string): Totals => ({
  supplier_id: supplierId,
  supplier_name: supplierId === 'supplier' ? '五金厂' : '布厂',
  purchased_quantity: purchased,
  received_quantity: received,
  remaining_quantity: String(Math.max(Number(purchased) - Number(received), 0))
});

const screw: DirectReceivingLine = {
  id: 'screw',
  part_name: '螺丝',
  category: '五金件',
  material_section: 'HARDWARE',
  material_section_display: '五金',
  unit: '个',
  demand_quantity: '200',
  purchased_quantity: '200',
  received_quantity: '4',
  suggested_supplier_category: 'HARDWARE',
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
  supplier_totals: [ordered('supplier', '200', '4')]
};
const fabric: DirectReceivingLine = {
  ...screw,
  id: 'fabric',
  part_name: '面料',
  category: '面料',
  material_section: 'FABRIC',
  material_section_display: '布面',
  unit: '米',
  demand_quantity: '50',
  purchased_quantity: '50',
  received_quantity: '0',
  suggested_supplier_category: 'FABRIC',
  supplier_totals: [ordered('supplier', '50', '0')]
};
const suppliers: DeliveryDetails['suppliers'] = [
  {
    id: 'supplier',
    supplier_name: '五金厂',
    supplier_categories: ['HARDWARE', 'TUBE'],
    pinyin_search: 'wujinchang wjc'
  },
  { id: 'other', supplier_name: '布厂', supplier_categories: ['FABRIC'], pinyin_search: 'buchang bc' },
  { id: 'third', supplier_name: '标准件厂', supplier_categories: ['HARDWARE'], pinyin_search: 'biaozhunjianchang bzjc' }
];
const pendingOf = (lines: DirectReceivingLine[]) => {
  const waiting = lines.flatMap(line => line.supplier_totals.filter(item => Number(item.remaining_quantity) > 0));
  return [...new Map(waiting.map(item => [item.supplier_id, item.supplier_name])).entries()].map(([id, name]) => ({
    id,
    supplier_name: name
  }));
};
function details(lines: DirectReceivingLine[] = [screw, fabric], etag = '"v1"', warnings: string[] = []) {
  vi.mocked(api.fetchDeliveryLines).mockResolvedValue({
    etag,
    data: {
      task_number: 'SC-001',
      order_number: 'XS-001',
      inbounds: [],
      lines,
      warnings,
      suppliers,
      pending_suppliers: pendingOf(lines)
    }
  });
}
async function openForm() {
  const wrapper = mountInboundForm();
  await flushPromises();
  const vm = formState(wrapper);
  const input = (index = 0) => wrapper.findAll('tbody tr')[index]!.findComponent(ElInput);
  const enter = (value: string, index = 0) => input(index).vm.$emit('update:modelValue', value);
  const panel = () => wrapper.find('.source-picker');
  const options = () => panel().findAll('.picker-option');
  /** 在面板上点选再确定 */
  const choose = async (...labels: string[]) => {
    for (const label of labels) {
      await options()
        .find(item => item.text().startsWith(label))!
        .trigger('click');
    }
    await panel().get('.el-button--primary').trigger('click');
    await flushPromises();
  };
  const submitted = () => vi.mocked(api.createDelivery).mock.calls[0]?.[0];
  return { wrapper, vm, enter, panel, options, choose, submitted };
}

describe('按任务收货', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    route.params.taskId = 'task';
    vi.spyOn(ElMessage, 'success').mockImplementation(() => ({ close: vi.fn() }));
    vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
      warehouses: [{ id: 'wh', warehouse_number: 'WH', warehouse_name: '材料仓' }],
      zones: [{ id: 'zone', warehouse: 'wh', zone_name: '库区' }]
    });
    vi.mocked(api.createDelivery).mockResolvedValue({
      sections: [
        { material_section: 'HARDWARE', material_section_display: '五金', line_count: 1, inbound_numbers: ['R1'] },
        { material_section: 'FABRIC', material_section_display: '面料', line_count: 1, inbound_numbers: ['R2'] }
      ]
    });
    details();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('全部缺少单重时展开 BOM 行号与原因，不能提交空单', async () => {
    const reason = 'BOM-01 第2行 铆钉 缺少单重，无法按公斤换算件数';
    details([], '"v1"', [reason]);
    const { wrapper, vm } = await openForm();
    expect(wrapper.get('details[open]').text()).toContain(reason);
    expect(vm.readyToSubmit).toBe(false);
    wrapper.unmount();
  });

  it('先选这次到的材料，供应商和还没到的数量按采购单带出，点一次提交', async () => {
    const { wrapper, vm, panel, options, choose, submitted } = await openForm();
    expect(api.fetchDeliveryLines).toHaveBeenCalledWith('task');
    expect(api.fetchEligibleMaterialPurchaseOrders).not.toHaveBeenCalled();
    expect(factTexts(wrapper)).toContain('生产任务单号 SC-001');
    expect(vm.rows).toHaveLength(0);
    expect(options().map(item => item.text())).toEqual(['五金待收 1', '布面待收 1']);
    expect(panel().get('.el-button--primary').attributes('disabled')).toBeDefined();
    await choose('五金', '布面');
    expect(panel().exists()).toBe(false);
    expect(wrapper.text()).not.toContain('入库记录');
    const tables = wrapper.findAll('table.receiving-table');
    expect(tables.map(table => table.attributes('aria-label'))).toEqual(['五金件', '面料']);
    const headers = headerTexts(tables[0]!);
    expect(headers).toContain('供应商');
    expect(headers.slice(-7, -3)).toEqual(['需求数量', '采购数量', '累计已收', '本次到货数量']);
    const cells = tables[0]!.findAll('tbody td').map(td => td.text());
    expect(cells.slice(-7, -4)).toEqual(['200 个', '200 个', '4 个']);
    // 每行和表头都能勾，选进来的默认勾上
    expect(wrapper.findAllComponents(ElCheckbox).every(item => item.props('modelValue'))).toBe(true);
    for (const table of tables) {
      expect(table.findAll('col')).toHaveLength(table.findAll('th').length);
      expect(table.findAll('td')).toHaveLength(table.findAll('th').length);
    }
    expect(vm.rows.map(row => [row.receivedQuantity, row.supplierId, row.zoneId])).toEqual([
      ['196', 'supplier', 'zone'],
      ['50', 'supplier', 'zone']
    ]);
    expect(wrapper.get('footer').text()).toContain('已勾选 2 项');
    expect(vm.readyToSubmit).toBe(true);
    vi.mocked(api.createDelivery).mockRejectedValueOnce(new AxiosError('timeout', 'ECONNABORTED'));
    await Promise.all([vm.submitReceiving(), vm.submitReceiving()]);
    const calls = vi.mocked(api.createDelivery).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[0]).toEqual(calls[1]);
    expect(calls[0]?.[1]).toBe('"v1"');
    expect(submitted()).toEqual({
      production_task_id: 'task',
      inbound_date: expect.any(String),
      remark: '',
      client_request_id: expect.any(String),
      items: [
        { line_key: 'screw', supplier_id: 'supplier', zone_id: 'zone', received_quantity: '196', remark: '' },
        { line_key: 'fabric', supplier_id: 'supplier', zone_id: 'zone', received_quantity: '50', remark: '' }
      ]
    });
    expect(vm.receiptCreated).toBe(true);
    expect(ElMessage.success).toHaveBeenCalledWith(
      expect.objectContaining({ message: '已入库 · 待质检：五金 1 样、面料 1 样，共生成 2 张入库单。' })
    );
    expect(push).toHaveBeenCalledWith({ name: 'purchase-inbounds' });
    wrapper.unmount();
  });

  it('没到的去掉勾就不入库、不催，点回来数量还在；比订单多也能收', async () => {
    const { wrapper, vm, enter, choose, submitted } = await openForm();
    await choose('五金', '布面');
    expect(wrapper.text()).not.toMatch(/全部到齐|清空/);
    const check = async (label: string, value: boolean) => {
      const box = wrapper.findAllComponents(ElCheckbox).find(item => item.props('ariaLabel') === label)!;
      box.vm.$emit('update:modelValue', value);
      await flushPromises();
    };
    const line = (index: number) => wrapper.findAll('tbody tr')[index]!;
    // 没到的那样连位置都没选，去掉勾就不再催
    vm.rows[1]!.zoneId = '';
    await flushPromises();
    expect(vm.unfinishedCount).toBe(1);
    await check('勾选第 2 项', false);
    expect(vm.unfinishedCount).toBe(0);
    expect(line(1).classes()).toContain('is-off');
    expect(line(1).text()).toContain('不入库');
    expect(vm.rows[1]!.receivedQuantity).toBe('50');
    expect(wrapper.get('footer').text()).toContain('已勾选 1 项');
    expect(vm.readyToSubmit).toBe(true);
    await check('勾选第 2 项', true);
    expect(vm.rows[1]!.receivedQuantity).toBe('50');
    await check('勾选第 2 项', false);
    enter('250');
    await flushPromises();
    expect(vm.overOrdered(vm.rows[0]!)).toBe('54 个');
    expect(line(0).text()).toContain('多收');
    expect(wrapper.find('.over-receipt-hint').exists()).toBe(false);
    await vm.submitReceiving();
    expect(submitted()?.items).toEqual([
      { line_key: 'screw', supplier_id: 'supplier', zone_id: 'zone', received_quantity: '250', remark: '' }
    ]);
    wrapper.unmount();
  });

  it('在没勾的行填数量就勾上，清掉就去掉勾；全选只勾还有货没到的', async () => {
    const plain = { ...screw, purchased_quantity: '', supplier_totals: [] };
    details([screw, { ...plain, id: 'nut', part_name: '螺母' }]);
    const { wrapper, vm, enter } = await openForm();
    const included = () => vm.rows.map(row => row.included);
    expect(included()).toEqual([true, false]);
    vm.setSelected(vm.rows, false);
    expect(included()).toEqual([false, false]);
    expect(vm.readyToSubmit).toBe(false);
    vm.allSelected = true;
    expect(included()).toEqual([true, false]);
    expect(vm.allSelected).toBe(true);
    enter('30', 1);
    expect(included()).toEqual([true, true]);
    enter('', 1);
    expect(included()).toEqual([true, false]);
    // 到了但没下单的，自己勾上后要把供应商和数量补全
    vm.setIncluded(vm.rows[1]!, true);
    expect(vm.unfinishedCount).toBe(1);
    wrapper.unmount();
  });

  it('也可以按供应商选：只列这家还没到的，供应商就是这家', async () => {
    details([{ ...screw, supplier_totals: [ordered('supplier', '200', '200'), ordered('other', '30', '10')] }, fabric]);
    const { wrapper, vm, options, choose } = await openForm();
    const bySupplier = async () => {
      await wrapper.findAll<HTMLInputElement>('.source-picker input[type="radio"]')[1]!.setValue();
      await flushPromises();
    };
    await bySupplier();
    expect(options().map(item => item.text())).toEqual(['布厂待收 1', '五金厂待收 1']);
    await choose('布厂');
    // 五金厂的螺丝已经到齐，布厂还差 20 个
    expect(vm.rows.map(row => [row.line.id, row.receivedQuantity, row.supplierId])).toEqual([['screw', '20', 'other']]);
    expect(
      wrapper
        .findAll('tbody td')
        .map(td => td.text())
        .slice(-7, -4)
    ).toEqual(['200 个', '30 个', '10 个']);
    await wrapper.get('[data-testid="pick-material"]').trigger('click');
    await choose('布厂', '五金厂');
    expect(vm.rows.map(row => [row.line.id, row.receivedQuantity])).toEqual([['fabric', '50']]);
    wrapper.unmount();
  });

  it('同一样料几家都没到齐：在那一行选是哪家送的，选了才带出这家的数量', async () => {
    details([{ ...screw, supplier_totals: [ordered('supplier', '200', '150'), ordered('other', '30', '10')] }]);
    const { wrapper, vm, enter } = await openForm();
    // 只有一类材料，不用选
    expect(wrapper.find('.source-picker').exists()).toBe(false);
    expect(vm.rows.map(row => [row.supplierId, row.receivedQuantity])).toEqual([['', '']]);
    vm.setRowSupplier(vm.rows[0]!, 'other');
    expect(vm.rows[0]!.receivedQuantity).toBe('20');
    vm.setRowSupplier(vm.rows[0]!, 'supplier');
    expect(vm.rows[0]!.receivedQuantity).toBe('50');
    enter('45');
    vm.setRowSupplier(vm.rows[0]!, 'other');
    expect(vm.rows[0]!.receivedQuantity).toBe('45');
    wrapper.unmount();
  });

  it('同一类里没下单的排在下面，以前供过的供应商排前面但不替人选，几样可以一次选好', async () => {
    const plain = { ...screw, purchased_quantity: '', supplier_totals: [] };
    details([
      { ...plain, id: 'nut', part_name: '螺母', known_supplier_ids: ['third', 'other'] },
      { ...plain, id: 'washer', part_name: '垫片' },
      screw
    ]);
    const { wrapper, vm, enter, submitted } = await openForm();
    expect(vm.rows.map(row => [row.line.id, row.supplierId, row.receivedQuantity])).toEqual([
      ['screw', 'supplier', '196'],
      ['nut', '', ''],
      ['washer', '', '']
    ]);
    const groups = vm.pick
      .supplierGroups(vm.rows[1]!.line)
      .map(item => [item.label, item.options.map(one => one.name)]);
    // 布厂以前供过，但档案里不做五金，不能选
    expect(groups).toEqual([
      ['以前供过这样料', ['标准件厂']],
      ['其他供应商', ['五金厂']]
    ]);
    expect(wrapper.findAll('tbody tr').map(row => row.text().includes('没下单'))).toEqual([false, true, true]);
    enter('250', 1);
    expect(vm.readyToSubmit).toBe(false);
    vm.setUnorderedSupplier('third');
    expect(vm.rows.map(row => row.supplierId)).toEqual(['supplier', 'third', 'third']);
    expect(vm.rows.map(row => row.receivedQuantity)).toEqual(['196', '250', '']);
    expect(vm.readyToSubmit).toBe(true);
    await vm.submitReceiving();
    expect(submitted()?.items.map(item => [item.line_key, item.supplier_id, item.received_quantity])).toEqual([
      ['screw', 'supplier', '196'],
      ['nut', 'third', '250']
    ]);
    wrapper.unmount();
  });

  it('重新选材料时，两次都选中的物料填过的数量留着；取消就不变', async () => {
    const { wrapper, vm, enter, panel, choose } = await openForm();
    await choose('五金');
    enter('8');
    await wrapper.get('[data-testid="pick-material"]').trigger('click');
    await choose('布面');
    expect(vm.rows.map(row => [row.line.id, row.receivedQuantity])).toEqual([
      ['screw', '8'],
      ['fabric', '50']
    ]);
    await wrapper.get('[data-testid="pick-material"]').trigger('click');
    await panel().findAll('.el-button')[0]!.trigger('click');
    expect(panel().exists()).toBe(false);
    expect(vm.rows).toHaveLength(2);
    wrapper.unmount();
  });

  it('已经到齐的也列出来，不带数量', async () => {
    details([{ ...screw, supplier_totals: [ordered('supplier', '200', '200')] }]);
    const { wrapper, vm } = await openForm();
    expect(vm.rows.map(row => [row.supplierId, row.receivedQuantity])).toEqual([['supplier', '']]);
    expect(wrapper.get('tbody tr').text()).toContain('已到齐');
    wrapper.unmount();
  });

  it('草稿按任务隔离，带回选的材料和填的数量；刷新保留手填并用新版本提交', async () => {
    const original = await openForm();
    await original.choose('五金', '布面');
    original.enter('10');
    original.vm.setIncluded(original.vm.rows[1]!, false);
    original.vm.saveDraft();
    original.wrapper.unmount();
    route.params.taskId = 'task2';
    const other = await openForm();
    await other.choose('五金', '布面');
    expect(other.vm.rows.map(row => row.receivedQuantity)).toEqual(['196', '50']);
    other.wrapper.unmount();
    route.params.taskId = 'task';
    const restored = await openForm();
    expect(restored.vm.pick.picked).toEqual(['HARDWARE', 'FABRIC']);
    expect(restored.panel().exists()).toBe(false);
    // 去掉勾的还是没勾，数量留着
    const kept = () => restored.vm.rows.map(row => [row.included, row.receivedQuantity]);
    expect(kept()).toEqual([
      [true, '10'],
      [false, '50']
    ]);
    restored.enter('11');
    details([{ ...screw, supplier_totals: [ordered('supplier', '200', '100')] }, fabric], '"v2"');
    await restored.vm.loadBase();
    expect(kept()).toEqual([
      [true, '11'],
      [false, '50']
    ]);
    expect(restored.wrapper.get('tbody tr').text()).toContain('100 个');
    await restored.vm.submitReceiving();
    expect(api.createDelivery).toHaveBeenCalledWith(expect.anything(), '"v2"');
    expect(localStorage.length).toBe(0);
    restored.wrapper.unmount();
  });

  it('按根管材带出还没到的根数，拒绝小数，允许超过采购数量', async () => {
    details([
      {
        ...screw,
        category: '管材',
        material_section: 'TUBE',
        raw_bar_length_m: '3.35',
        weight_unit: true,
        unit: 'KG',
        receipt_quantity_mode: 'ROOTS',
        suggested_supplier_category: 'TUBE',
        purchased_quantity: '6',
        supplier_totals: [ordered('supplier', '6', '4')]
      }
    ]);
    const { wrapper, vm, enter, submitted } = await openForm();
    expect(vm.rows[0]).toMatchObject({ supplierId: 'supplier', receivedQuantity: '2', quantityInputUnit: '根' });
    expect(
      wrapper
        .findAll('tbody td')
        .map(td => td.text())
        .slice(-7, -4)
    ).toEqual(['200 根', '6 根', '4 根']);
    enter('1.5');
    expect(vm.readyToSubmit).toBe(false);
    enter('7');
    expect(vm.readyToSubmit).toBe(true);
    await vm.submitReceiving();
    expect(submitted()?.items).toEqual([
      {
        line_key: 'screw',
        supplier_id: 'supplier',
        zone_id: 'zone',
        received_bar_count: '7',
        raw_bar_length_m: '3.35',
        remark: ''
      }
    ]);
    wrapper.unmount();
  });

  it('计重五金按公斤提交；品名上设的位置优先带出，可以改到别的位置', async () => {
    vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
      warehouses: [{ id: 'wh', warehouse_number: 'WH', warehouse_name: '材料仓' }],
      zones: [
        { id: 'zone', warehouse: 'wh', zone_name: 'A 区' },
        { id: 'last', warehouse: 'wh', zone_name: 'B 区' }
      ]
    });
    const weighed = {
      ...screw,
      measurement_kind: 'HARDWARE_WEIGHT',
      quantity_unit: '片',
      unit_weight_kg: '0.001',
      unit: 'KG',
      suggested_zone_id: 'last',
      supplier_totals: [ordered('supplier', '5', '3'), ordered('other', '1', '1')]
    };
    details([weighed, { ...fabric, suggested_zone_id: null }]);
    const { wrapper, vm, enter, choose, submitted } = await openForm();
    await choose('五金', '布面');
    expect(vm.rows.map(row => [row.receivedQuantity, row.zoneId])).toEqual([
      ['2', 'last'],
      ['50', '']
    ]);
    expect(
      wrapper
        .get('tbody tr')
        .findAll('td')
        .map(td => td.text())
        .slice(-7, -4)
    ).toEqual(['200 kg', '5 kg', '3 kg']);
    enter('', 1);
    enter('1.25');
    expect(vm.rowPlaces(vm.rows[0]!.line).map(item => item.label)).toEqual(['材料仓 / A 区', '材料仓 / B 区']);
    vm.setRowPlace(vm.rows[0]!, 'zone');
    expect(vm.rows.map(row => [row.warehouseId, row.zoneId])).toEqual([
      ['wh', 'zone'],
      ['wh', '']
    ]);
    expect(vm.readyToSubmit).toBe(true);
    await vm.submitReceiving();
    expect(submitted()?.items).toEqual([
      { line_key: 'screw', supplier_id: 'supplier', zone_id: 'zone', received_weight_kg: '1.25', remark: '' }
    ]);
    wrapper.unmount();
  });

  describe('包材、塑料件、辅料分楼层', () => {
    const part = (id: string, section: string, zone: string | null, extra: object = {}): DirectReceivingLine => ({
      ...screw,
      id,
      part_name: id,
      material_section: section as DirectReceivingLine['material_section'],
      material_section_display: { PACKAGING: '包材', PLASTIC: '塑料件', TUBE: '管材' }[section]!,
      suggested_warehouse_id: null,
      suggested_zone_id: zone,
      material_catalog_id: `${id}-catalog`,
      ...extra
    });
    const pole = part('钢管', 'TUBE', 'tube-1');
    const label = part('水洗标', 'PACKAGING', 'pack-3');
    const carton = part('纸箱', 'PACKAGING', 'pack-4');
    const bag = part('塑料袋', 'PACKAGING', null);
    const cap = part('管塞', 'PLASTIC', 'metal-4');

    function floorDetails(lines: DirectReceivingLine[], etag = '"v1"') {
      details(lines, etag);
      const loaded = vi.mocked(api.fetchDeliveryLines).getMockImplementation()!;
      vi.mocked(api.fetchDeliveryLines).mockImplementation(async id => {
        const response = await loaded(id);
        const floors = [
          { material_section: 'PACKAGING', floor: '三楼', zone_id: 'pack-3' },
          { material_section: 'PACKAGING', floor: '四楼', zone_id: 'pack-4' },
          { material_section: 'PLASTIC', floor: '三楼', zone_id: 'aux-3' },
          { material_section: 'PLASTIC', floor: '四楼', zone_id: 'metal-4' }
        ];
        return { ...response, data: { ...response.data, floors } };
      });
    }
    async function openFloors() {
      const opened = await openForm();
      const pickFloor = async (name: string) => {
        await opened
          .panel()
          .findAll('[aria-label="楼层"] button')
          .find(item => item.text().startsWith(name))!
          .trigger('click');
      };
      const reopen = () => opened.wrapper.get('[data-testid="pick-material"]').trigger('click');
      const names = () => opened.vm.rows.map(row => row.line.id);
      return { ...opened, pickFloor, reopen, names };
    }

    beforeEach(() => {
      vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
        warehouses: [
          { id: 'tube', warehouse_number: 'T', warehouse_name: '管材仓' },
          { id: 'pack', warehouse_number: 'P', warehouse_name: '包材仓' },
          { id: 'aux', warehouse_number: 'A', warehouse_name: '辅料仓' },
          { id: 'metal', warehouse_number: 'M', warehouse_name: '五金仓' }
        ],
        zones: [
          { id: 'tube-1', warehouse: 'tube', zone_name: '一楼' },
          { id: 'pack-3', warehouse: 'pack', zone_name: '三楼' },
          { id: 'pack-4', warehouse: 'pack', zone_name: '四楼' },
          { id: 'aux-3', warehouse: 'aux', zone_name: '三楼' },
          { id: 'metal-4', warehouse: 'metal', zone_name: '四楼' }
        ]
      });
      const placed = [pole, label, carton, bag, cap].map(line => ({
        ...line,
        suggested_warehouse_id: { 'tube-1': 'tube', 'pack-3': 'pack', 'pack-4': 'pack', 'metal-4': 'metal' }[
          line.suggested_zone_id ?? ''
        ]
      }));
      floorDetails(placed as DirectReceivingLine[]);
    });

    it('只选管材没有楼层；选了包材才有，不点就是都列出来', async () => {
      const { wrapper, options, panel, choose, names } = await openFloors();
      const click = (index: number) => options()[index]!.trigger('click');
      await click(0);
      expect(panel().find('[aria-label="楼层"]').exists()).toBe(false);
      await click(0);
      await choose('包材');
      expect(names()).toEqual(['水洗标', '纸箱', '塑料袋']);
      expect(wrapper.text()).not.toContain('只看');
      wrapper.unmount();
    });

    it('点了三楼只列三楼的，管材照常；没选过位置的也列着但不勾，勾上就放三楼', async () => {
      const { wrapper, vm, options, choose, pickFloor, names, submitted } = await openFloors();
      await options()[0]!.trigger('click');
      await options()[1]!.trigger('click');
      await pickFloor('三楼');
      expect(wrapper.get('[aria-label="楼层"]').text()).toContain('没选过位置的 1 样也会列出来');
      await choose();
      expect(names()).toEqual(['钢管', '水洗标', '塑料袋']);
      expect(vm.rows.map(row => [row.included, row.zoneId])).toEqual([
        [true, 'tube-1'],
        [true, 'pack-3'],
        [false, '']
      ]);
      expect(wrapper.text()).toContain('只看三楼，共 3 项，四楼还有 1 样待收');
      expect(wrapper.findAll('tbody tr')[2]!.text()).toContain('没选位置');
      expect(vm.readyToSubmit).toBe(true);
      // 全选不替人认领没选过位置的
      vm.allSelected = false;
      vm.allSelected = true;
      expect(vm.rows.map(row => row.included)).toEqual([true, true, false]);
      vm.setIncluded(vm.rows[2]!, true);
      expect(vm.rows[2]).toMatchObject({ warehouseId: 'pack', zoneId: 'pack-3' });
      await vm.submitReceiving();
      expect(submitted()?.items.map(item => [item.line_key, item.zone_id])).toEqual([
        ['钢管', 'tube-1'],
        ['水洗标', 'pack-3'],
        ['塑料袋', 'pack-3']
      ]);
      wrapper.unmount();
    });

    it('换到四楼，没选过位置的重新勾，不带三楼的位置；再点一次楼层就都看', async () => {
      const { wrapper, vm, choose, pickFloor, reopen, names, options } = await openFloors();
      await options()[1]!.trigger('click');
      await pickFloor('三楼');
      await choose();
      vm.setIncluded(vm.rows[1]!, true);
      await reopen();
      await pickFloor('四楼');
      await choose();
      expect(names()).toEqual(['纸箱', '塑料袋']);
      expect(vm.rows[1]).toMatchObject({ included: false, zoneId: '' });
      await reopen();
      await pickFloor('四楼');
      await choose();
      expect(names()).toEqual(['水洗标', '纸箱', '塑料袋']);
      wrapper.unmount();
    });

    it('只有一类材料但分在两层，也弹出来选楼层；都在一层就不弹', async () => {
      floorDetails([label, carton]);
      const both = await openFloors();
      expect(both.panel().find('[aria-label="楼层"]').exists()).toBe(true);
      await both.pickFloor('四楼');
      await both.choose();
      expect(both.names()).toEqual(['纸箱']);
      both.wrapper.unmount();
      floorDetails([carton]);
      const one = await openFloors();
      expect(one.panel().exists()).toBe(false);
      expect(one.names()).toEqual(['纸箱']);
      one.wrapper.unmount();
    });

    it('改楼层：以后都放四楼就从三楼这边消失，只这次就留着，关掉就不变', async () => {
      const { wrapper, vm, choose, pickFloor, names, options } = await openFloors();
      await options()[1]!.trigger('click');
      await pickFloor('三楼');
      await choose();
      const ask = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('close');
      await vm.changePlace(vm.rows[0]!, 'pack-4');
      expect(ask.mock.calls[0]![0]).toContain('平时放包材仓 / 三楼');
      expect(vm.rows[0]!.zoneId).toBe('pack-3');
      ask.mockRejectedValueOnce('cancel');
      await vm.changePlace(vm.rows[0]!, 'pack-4');
      expect(vm.rows[0]!.zoneId).toBe('pack-4');
      expect(names()).toContain('水洗标');
      expect(api.moveDeliveryPlace).not.toHaveBeenCalled();
      ask.mockResolvedValueOnce('confirm' as never);
      vi.mocked(api.moveDeliveryPlace).mockResolvedValue({
        line_keys: ['水洗标'],
        zone_id: 'pack-4',
        warehouse_id: 'pack'
      });
      await vm.changePlace(vm.rows[0]!, 'pack-4');
      expect(api.moveDeliveryPlace).toHaveBeenCalledWith({
        production_task_id: 'task',
        line_keys: ['水洗标'],
        zone_id: 'pack-4'
      });
      expect(names()).toEqual(['塑料袋']);
      expect(wrapper.text()).toContain('四楼还有 2 样待收');
      wrapper.unmount();
    });

    it('转走的料在页面上留着提示，点“改回来”就回到这一层', async () => {
      const { wrapper, vm, choose, pickFloor, names, options } = await openFloors();
      await options()[1]!.trigger('click');
      await pickFloor('三楼');
      await choose();
      vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
      vi.mocked(api.moveDeliveryPlace).mockImplementation(async ({ line_keys: keys, zone_id: zone }) => ({
        line_keys: keys,
        zone_id: zone,
        warehouse_id: 'pack'
      }));
      await vm.changePlace(vm.rows[0]!, 'pack-4');
      await flushPromises();
      expect(names()).toEqual(['塑料袋']);
      expect(wrapper.get('.moved-place').text()).toContain('「水洗标」已转到包材仓 / 四楼，以后在那边收。');
      await wrapper.get('.moved-place button').trigger('click');
      await flushPromises();
      expect(vi.mocked(api.moveDeliveryPlace).mock.calls[1]![0]).toMatchObject({ zone_id: 'pack-3' });
      expect(names()).toContain('水洗标');
      expect(wrapper.find('.moved-place').exists()).toBe(false);
      wrapper.unmount();
    });

    it('没改成就还是原来的；没选过位置的和管材直接改，不问', async () => {
      const { wrapper, vm, choose, options } = await openFloors();
      await options()[0]!.trigger('click');
      await choose('包材');
      const failed = vi.spyOn(ElMessage, 'error').mockImplementation(() => ({ close: vi.fn() }));
      const ask = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValueOnce('confirm' as never);
      vi.mocked(api.moveDeliveryPlace).mockRejectedValueOnce(new Error('x'));
      await vm.changePlace(vm.rows[1]!, 'pack-4');
      expect(failed).toHaveBeenCalled();
      expect(vm.rows[1]!.zoneId).toBe('pack-3');
      expect(vm.locked).toBe(false);
      await vm.changePlace(vm.rows[0]!, 'pack-4');
      await vm.changePlace(vm.rows[3]!, 'pack-4');
      expect(ask).toHaveBeenCalledTimes(1);
      expect([vm.rows[0]!.zoneId, vm.rows[3]!.zoneId]).toEqual(['pack-4', 'pack-4']);
      wrapper.unmount();
    });

    it('别人把品名改到四楼后刷新：自动带出的位置跟着换，填的数量留着', async () => {
      const { wrapper, vm, enter, choose } = await openFloors();
      await choose('包材');
      enter('7');
      floorDetails([{ ...label, suggested_zone_id: 'pack-4', suggested_warehouse_id: 'pack' }, carton], '"v2"');
      await vm.loadBase();
      expect(vm.rows[0]).toMatchObject({ receivedQuantity: '7', zoneId: 'pack-4' });
      wrapper.unmount();
    });
  });
});
