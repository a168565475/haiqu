import { type VueWrapper, flushPromises } from '@vue/test-utils';
import { ElMessage, ElTooltip } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import { mountInboundForm } from './spec-support';

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { purchaseOrderId: 'order-1' } }),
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
  fetchMaterialReceivingOptions: vi.fn(),
  fetchEligibleMaterialPurchaseOrders: vi.fn(),
  fetchEligibleMaterialLinesWithVersion: vi.fn(),
  createMaterialReceiving: vi.fn(),
  createSampleMaterialReceiving: vi.fn()
}));

const materials = [
  { name: '铆钉', unit: '个', weight: '0.00396000', received: '1136' },
  { name: '垫片', unit: '片', weight: '0.00101645', received: '4427' }
];
const mounted: VueWrapper[] = [];
function render() {
  const wrapper = mountInboundForm();
  mounted.push(wrapper);
  return wrapper;
}
async function receiving(
  material = materials[0]!,
  overrides: Record<string, unknown> = {},
  additionalRows: Record<string, unknown>[] = []
) {
  const line = {
    id: 'line-1',
    line_number: 1,
    category: '五金',
    part_name: material.name,
    unit: 'KG',
    measurement_kind: 'HARDWARE_WEIGHT',
    quantity_unit: material.unit,
    piece_unit: material.unit,
    unit_weight_kg: material.weight,
    purchased_quantity: '6',
    remaining_quantity: '4.5',
    remaining_weight_kg: '4.5',
    suggested_warehouse_id: 'wh',
    ...overrides
  };
  vi.mocked(api.fetchEligibleMaterialLinesWithVersion).mockResolvedValue({
    data: [line, ...additionalRows.map(row => ({ ...line, ...row }))],
    etag: '"receiving-v1"'
  } as never);
  const wrapper = render();
  await flushPromises();
  return wrapper;
}
const submit = (wrapper: VueWrapper) => wrapper.get<HTMLButtonElement>('.submit-bar .el-button--primary');

describe('铆钉垫片按公斤入库', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
      warehouses: [{ id: 'wh', warehouse_number: 'CK01', warehouse_name: '材料仓' }],
      zones: [{ id: 'zone', warehouse: 'wh', zone_name: '五金区' }]
    });
    vi.mocked(api.fetchEligibleMaterialPurchaseOrders).mockResolvedValue([
      { id: 'order-1', order_number: 'CG01', supplier_names: ['供应商'], remaining_line_count: 1 }
    ] as never);
    vi.mocked(api.createMaterialReceiving).mockResolvedValue({} as never);
  });
  afterEach(() => {
    mounted.splice(0).forEach(wrapper => wrapper.unmount());
    ElMessage.closeAll();
    vi.restoreAllMocks();
  });

  it.each(materials)('$name只在重量框聚焦时显示整件换算，提交实称公斤', async material => {
    const wrapper = await receiving(material);
    const input = wrapper.get<HTMLInputElement>('input[aria-label="第 1 项到货重量"]');
    expect(input.element.value).toBe('4.5');
    expect(wrapper.find('.hardware-reference').exists()).toBe(false);
    expect(wrapper.text()).not.toContain('（参考');
    expect(wrapper.find('input[aria-label*="实收"]').exists()).toBe(false);
    expect(wrapper.get('.purchase-quantity-cell').text()).toBe('6 KG');
    const tip = () => wrapper.findAllComponents(ElTooltip).find(component => component.props('placement') === 'bottom');
    expect(tip()).toBeUndefined();
    await input.trigger('focus');
    expect(tip()?.props('visible')).toBe(true);
    const singleWeight = material.unit === '个' ? '每个 0.00396 公斤' : '每片 0.00101645 公斤';
    expect(tip()?.props('content')).toBe(`${singleWeight}，折合 ${material.received} ${material.unit}`);
    await input.setValue('1');
    expect(tip()?.props('content')).toBe(`${singleWeight}，折合 ${material.unit === '个' ? '252 个' : '983 片'}`);
    await input.setValue('0.0001');
    expect(tip()?.props('content')).toBe(`${singleWeight}，折合 0 ${material.unit}`);
    await input.setValue('1');
    await input.trigger('blur');
    expect(tip()).toBeUndefined();
    expect(submit(wrapper).element.disabled).toBe(false);
    await submit(wrapper).trigger('click');
    await flushPromises();
    const payload = vi.mocked(api.createMaterialReceiving).mock.calls[0]![0];
    expect(payload.items).toEqual([
      {
        purchase_order_line_id: 'line-1',
        zone_id: 'zone',
        received_weight_kg: '1',
        expected_remaining_quantity: '4.5',
        remark: ''
      }
    ]);
  });

  it('计重管材在重量框下方随输入显示整根数，编辑时收起规格悬浮提示', async () => {
    const wrapper = await receiving(materials[0]!, {
      measurement_kind: 'PIPE',
      raw_bar_length_m: '6',
      raw_bar_weight_kg: '2.5000'
    });
    const input = wrapper.get('input[aria-label="第 1 项到货重量"]');
    const tips = wrapper.findAllComponents(ElTooltip);
    const result = () => wrapper.findAllComponents(ElTooltip).find(tip => tip.props('placement') === 'bottom');
    const specification = tips.find(tip => tip.props('placement') === 'top')!;
    await wrapper.get('tr[data-row-id]').trigger('mouseenter');
    expect(specification.props('visible')).toBe(true);
    expect(result()).toBeUndefined();
    await input.trigger('focus');
    expect(specification.props('visible')).toBe(false);
    expect(result()?.props('visible')).toBe(true);
    expect(result()?.props('content')).toBe('每根 2.5 公斤，折合 1 根');
    expect(input.attributes('title')).toBeUndefined();
    await input.setValue('2.49');
    expect(result()?.props('content')).toBe('每根 2.5 公斤，折合 0 根，本次入库至少需要 1 根');
    await input.trigger('blur');
    expect(input.attributes('title')).toContain('至少');
    await input.trigger('focus');
    await input.setValue('');
    expect(result()).toBeUndefined();
    await input.setValue('2.5');
    expect(result()?.props('content')).toBe('每根 2.5 公斤，折合 1 根');
    await input.trigger('blur');
    expect(result()).toBeUndefined();
  });

  it('计重管材缺少采购单根重量时在重量框提示具体原因', async () => {
    const wrapper = await receiving(materials[0]!, {
      measurement_kind: 'PIPE',
      raw_bar_length_m: '6',
      raw_bar_weight_kg: null
    });
    const input = wrapper.get('input[aria-label="第 1 项到货重量"]');
    expect(input.attributes('title')).toContain('单根重量未记录或无效');
    await input.trigger('focus');
    const result = wrapper.findAllComponents(ElTooltip).find(tip => tip.props('placement') === 'bottom')!;
    expect(result.props('visible')).toBe(true);
    expect(result.props('content')).toContain('单根重量未记录或无效');
    expect(submit(wrapper).element.disabled).toBe(true);
  });

  it('在两行重量框之间切换时即时移除旧气泡，只在新输入框显示当前换算', async () => {
    const wrapper = await receiving(materials[0]!, {}, [
      { id: 'pipe', measurement_kind: 'PIPE', raw_bar_length_m: '6', raw_bar_weight_kg: '2.5' }
    ]);
    const inputs = wrapper.findAll('input[aria-label$="项到货重量"]');
    const tips = () => wrapper.findAllComponents(ElTooltip).filter(tip => tip.props('placement') === 'bottom');
    await inputs[0]!.trigger('focus');
    expect(tips()).toHaveLength(1);
    const first = tips()[0]!;
    expect(first.props('content')).toBe('每个 0.00396 公斤，折合 1136 个');
    await inputs[0]!.trigger('blur');
    await inputs[1]!.trigger('focus');
    expect(tips()).toHaveLength(1);
    expect(tips()[0]!.vm === first.vm).toBe(false);
    expect(tips()[0]!.props('content')).toBe('每根 2.5 公斤，折合 1 根');
    expect(tips()[0]!.props('virtualRef')).toBe(inputs[1]!.element.closest('.quantity-input'));
    await inputs[1]!.trigger('blur');
    expect(tips()).toHaveLength(0);
  });

  it.each(materials)('$name缺少单重时明确阻止折算和提交', async material => {
    const wrapper = await receiving(material, { unit_weight_kg: null });
    expect(wrapper.get('input[aria-label="第 1 项到货重量"]').attributes('title')).toContain('单件重量未记录或无效');
    expect(wrapper.find('.hardware-reference').exists()).toBe(false);
    expect(submit(wrapper).element.disabled).toBe(true);
    await submit(wrapper).trigger('click');
    expect(api.createMaterialReceiving).not.toHaveBeenCalled();
  });

  it.each(materials)('$name超量或超精度重量不提交，改回有效值可恢复', async material => {
    const wrapper = await receiving(material);
    const input = wrapper.get('input[aria-label="第 1 项到货重量"]');
    for (const invalid of ['0', '-1', '4.5001', '0.12345', 'abc']) {
      await input.setValue(invalid);
      await flushPromises();
      expect(submit(wrapper).element.disabled).toBe(true);
    }
    await input.setValue('1');
    await flushPromises();
    expect(submit(wrapper).element.disabled).toBe(false);
  });

  it.each(materials)('$name正公斤数折算为参考0个时仍可收货', async material => {
    const received = await receiving(material, { remaining_quantity: '0.0001', remaining_weight_kg: '0.0001' });
    expect(received.find('.hardware-reference').exists()).toBe(false);
    expect(submit(received).element.disabled).toBe(false);
    await submit(received).trigger('click');
    await flushPromises();
    expect(vi.mocked(api.createMaterialReceiving).mock.calls[0]![0]).toMatchObject({
      items: [{ received_weight_kg: '0.0001' }]
    });
  });

  it.each(['KG', '千克', '公斤'])('原单位为%s时保留公斤小数，不出现件数参考或单重要求', async unit => {
    const received = await receiving(materials[0]!, { quantity_unit: unit, piece_unit: unit, unit_weight_kg: null });
    const input = received.get('input[aria-label="第 1 项到货重量"]');
    await input.trigger('focus');
    await input.setValue('0.0001');
    await flushPromises();
    expect(
      received.findAllComponents(ElTooltip).some(tip => tip.props('placement') === 'bottom' && tip.props('visible'))
    ).toBe(false);
    expect(received.find('.hardware-reference').exists()).toBe(false);
    expect(submit(received).element.disabled).toBe(false);
    await submit(received).trigger('click');
    await flushPromises();
    expect(vi.mocked(api.createMaterialReceiving).mock.calls[0]![0]).toMatchObject({
      items: [{ received_weight_kg: '0.0001' }]
    });
  });
});
