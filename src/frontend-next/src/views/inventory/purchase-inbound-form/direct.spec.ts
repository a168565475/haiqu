import { flushPromises } from '@vue/test-utils';
import { ElCheckbox, ElInput, ElMessage } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import type { DeliveryDetails, DirectReceivingLine } from '@/types/inventory';
import { factTexts, formState, headerTexts, mountInboundForm } from './spec-support';
import { UNORDERED } from './use-delivery-supplier';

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
  unit: '米',
  demand_quantity: '50',
  purchased_quantity: '50',
  received_quantity: '0',
  suggested_supplier_category: 'FABRIC',
  supplier_totals: [ordered('supplier', '50', '0')]
};
const suppliers: DeliveryDetails['suppliers'] = [
  { id: 'supplier', supplier_name: '五金厂', supplier_categories: ['HARDWARE', 'TUBE'] },
  { id: 'other', supplier_name: '布厂', supplier_categories: ['FABRIC'] }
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
  /** 下拉被屏蔽了，直接改选中的值再触发一次切换 */
  const choose = async (choice: string, actual = '') => {
    Object.assign(vm.delivery, { choice, actualSupplierId: actual });
    vm.supplierChanged();
    await flushPromises();
  };
  const submitted = () => vi.mocked(api.createDelivery).mock.calls[0]?.[0];
  return { wrapper, vm, enter, choose, submitted };
}

describe('按任务收一车货', () => {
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

  it('只有一家没到齐时自动选上，各类材料一张表，数量按还没到的带出，点一次提交', async () => {
    const { wrapper, vm, submitted } = await openForm();
    expect(api.fetchDeliveryLines).toHaveBeenCalledWith('task');
    expect(api.fetchEligibleMaterialPurchaseOrders).not.toHaveBeenCalled();
    expect(factTexts(wrapper)).toContain('生产任务单号 SC-001');
    expect(vm.delivery.choice).toBe('supplier');
    const tables = wrapper.findAll('table.receiving-table');
    expect(tables.map(table => table.attributes('aria-label'))).toEqual(['五金件', '面料']);
    const headers = headerTexts(tables[0]!);
    expect(headers).not.toContain('供应商');
    expect(headers).not.toContain('需求数量');
    expect(headers.slice(-8, -4)).toEqual(['采购数量', '累计已收', '未到数量', '本次到货数量']);
    const cells = tables[0]!.findAll('tbody td').map(td => td.text());
    expect(cells.slice(-8, -5)).toEqual(['200 个', '4 个', '196 个']);
    expect(wrapper.findComponent(ElCheckbox).exists()).toBe(false);
    for (const table of tables) {
      expect(table.findAll('col')).toHaveLength(table.findAll('th').length);
      expect(table.findAll('td')).toHaveLength(table.findAll('th').length);
    }
    expect(vm.rows.map(row => [row.receivedQuantity, row.supplierId, row.zoneId])).toEqual([
      ['196', 'supplier', 'zone'],
      ['50', 'supplier', 'zone']
    ]);
    expect(wrapper.get('footer').text()).toContain('已填 2 项');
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

  it('只到一部分：清空后填到了的那几样，没填的不入库；全部到齐一键填回；比订单多也能收', async () => {
    const { wrapper, vm, enter, submitted } = await openForm();
    const buttons = () => wrapper.findAll('button').filter(button => ['全部到齐', '清空'].includes(button.text()));
    expect(buttons()).toHaveLength(2);
    await buttons()[1]!.trigger('click');
    expect(vm.selectedRows).toHaveLength(0);
    expect(vm.readyToSubmit).toBe(false);
    expect(wrapper.get('tbody tr').text()).toContain('未填写');
    enter('0', 1);
    expect(vm.readyToSubmit).toBe(false);
    enter('8', 1);
    await flushPromises();
    expect(wrapper.get('footer').text()).toContain('已填 1 项');
    expect(vm.readyToSubmit).toBe(true);
    await buttons()[0]!.trigger('click');
    expect(vm.rows.map(row => row.receivedQuantity)).toEqual(['196', '50']);
    enter('', 1);
    enter('250');
    await flushPromises();
    expect(vm.overOrdered(vm.rows[0]!)).toBe('54 个');
    expect(wrapper.get('tbody tr').text()).toContain('多收');
    expect(wrapper.find('.over-receipt-hint').exists()).toBe(false);
    expect(vm.readyToSubmit).toBe(true);
    await vm.submitReceiving();
    expect(submitted()?.items).toEqual([
      { line_key: 'screw', supplier_id: 'supplier', zone_id: 'zone', received_quantity: '250', remark: '' }
    ]);
    wrapper.unmount();
  });

  it('几家都没到齐时先选是哪家送的，表上只列这家还没到的料；换一家就换成那家的', async () => {
    details([{ ...screw, supplier_totals: [ordered('supplier', '200', '200'), ordered('other', '30', '10')] }, fabric]);
    const { wrapper, vm, choose } = await openForm();
    expect(vm.delivery.choice).toBe('');
    expect(vm.rows).toHaveLength(0);
    expect(wrapper.get('.table-empty').text()).toBe('先在上面选这次是哪家供应商送的货。');
    expect(vm.readyToSubmit).toBe(false);
    await choose('other');
    // 五金厂的螺丝已经到齐，布厂还差 20 个
    expect(vm.rows.map(row => [row.line.id, row.receivedQuantity, row.supplierId])).toEqual([['screw', '20', 'other']]);
    expect(
      wrapper
        .findAll('tbody td')
        .map(td => td.text())
        .slice(-8, -5)
    ).toEqual(['30 个', '10 个', '20 个']);
    await choose('supplier');
    expect(vm.rows.map(row => [row.line.id, row.receivedQuantity])).toEqual([['fabric', '50']]);
    wrapper.unmount();
  });

  it('没下采购单的到货：再选实际是哪家送的，只列这家做的那几类，数量自己填', async () => {
    details([
      { ...screw, purchased_quantity: '', supplier_totals: [] },
      { ...fabric, purchased_quantity: '', supplier_totals: [] }
    ]);
    const { wrapper, vm, enter, choose, submitted } = await openForm();
    expect(vm.delivery.choice).toBe(UNORDERED);
    expect(vm.rows).toHaveLength(0);
    expect(wrapper.get('.table-empty').text()).toBe('先在上面选实际送货的供应商。');
    await choose(UNORDERED, 'supplier');
    expect(vm.rows.map(row => [row.line.id, row.receivedQuantity, row.supplierId])).toEqual([
      ['screw', '', 'supplier']
    ]);
    const headers = headerTexts(wrapper);
    expect(headers).not.toContain('未到数量');
    expect(headers.slice(-8, -4)).toEqual(['需求数量', '采购数量', '累计已收', '本次到货数量']);
    expect(
      wrapper
        .findAll('tbody td')
        .map(td => td.text())
        .slice(-8, -5)
    ).toEqual(['200 个', '—', '4 个']);
    expect(wrapper.findAll('button').some(button => button.text() === '全部到齐')).toBe(false);
    expect(vm.readyToSubmit).toBe(false);
    enter('250');
    expect(vm.readyToSubmit).toBe(true);
    await vm.submitReceiving();
    expect(submitted()?.items).toEqual([
      { line_key: 'screw', supplier_id: 'supplier', zone_id: 'zone', received_quantity: '250', remark: '' }
    ]);
    wrapper.unmount();
  });

  it('草稿按任务隔离，带回选的供应商和填的数量；刷新保留手填并用新版本提交', async () => {
    const original = await openForm();
    original.enter('10');
    original.enter('', 1);
    original.vm.saveDraft();
    original.wrapper.unmount();
    route.params.taskId = 'task2';
    const other = await openForm();
    expect(other.vm.rows.map(row => row.receivedQuantity)).toEqual(['196', '50']);
    other.wrapper.unmount();
    route.params.taskId = 'task';
    const restored = await openForm();
    expect(restored.vm.delivery.choice).toBe('supplier');
    // 特意清空的那一行不会被重新带出数量
    expect(restored.vm.rows.map(row => row.receivedQuantity)).toEqual(['10', '']);
    restored.enter('11');
    details([{ ...screw, supplier_totals: [ordered('supplier', '200', '100')] }, fabric], '"v2"');
    await restored.vm.loadBase();
    expect(restored.vm.rows.map(row => row.receivedQuantity)).toEqual(['11', '']);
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
        .slice(-8, -5)
    ).toEqual(['6 根', '4 根', '2 根']);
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

  it('计重五金按公斤提交；上次用的库区优先带出，批量库区只应用到已填行', async () => {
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
    const { wrapper, vm, enter, submitted } = await openForm();
    expect(vm.rows.map(row => [row.receivedQuantity, row.zoneId])).toEqual([
      ['2', 'last'],
      ['50', '']
    ]);
    expect(
      wrapper
        .get('tbody tr')
        .findAll('td')
        .map(td => td.text())
        .slice(-8, -5)
    ).toEqual(['5 kg', '3 kg', '2 kg']);
    enter('', 1);
    enter('1.25');
    Object.assign(vm.bulk, { warehouseId: 'wh', zoneId: 'zone' });
    vm.applyBulkZone();
    expect(vm.rows.map(row => row.zoneId)).toEqual(['zone', '']);
    expect(vm.readyToSubmit).toBe(true);
    await vm.submitReceiving();
    expect(submitted()?.items).toEqual([
      { line_key: 'screw', supplier_id: 'supplier', zone_id: 'zone', received_weight_kg: '1.25', remark: '' }
    ]);
    wrapper.unmount();
  });
});
