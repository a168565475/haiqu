import { defineComponent, reactive } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElInput, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as groupsApi from '@/api/purchaseGroups';
import * as api from '@/api/purchaseOrders';
import type { PurchaseOrderDetail } from '@/types/purchaseOrder';
import PurchaseSetPricingDialog from '../PurchaseSetPricingDialog.vue';
import { purchaseMaterialName, purchaseMaterialSpecification } from '../purchaseMaterialDisplay';
import OrderConfirm from './index.vue';
import { confirmationErrors, updatePayload } from './order-draft';
import { amountScaled, lineAmount } from './order-line';
import { useOrderConfirm } from './use-order-confirm';

type Line = PurchaseOrderDetail['lines'][number];

const state = vi.hoisted(() => ({
  push: vi.fn(),
  route: { params: { id: 'order-1' } } as { params: { id: string } },
  denied: [] as string[]
}));
vi.mock('vue-router', () => ({ useRouter: () => ({ push: state.push }), useRoute: () => state.route }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    hasPermission: (name: string) => !state.denied.includes(name),
    moduleCan: (name: string) => !state.denied.includes(name)
  })
}));
vi.mock('@/api/purchaseOrders', async original => ({
  ...(await original<typeof import('@/api/purchaseOrders')>()),
  fetchVersionedPurchaseOrder: vi.fn(),
  fetchPurchaseOrderSupplierOptions: vi.fn(),
  updatePurchaseOrder: vi.fn(),
  confirmVersionedPurchaseOrder: vi.fn()
}));
vi.mock('@/api/purchaseGroups', async original => ({
  ...(await original<typeof import('@/api/purchaseGroups')>()),
  fetchVersionedPurchaseGroup: vi.fn()
}));

const meterPipe = {
  id: 'line-1',
  line_number: 1,
  raw_bar_length_m: '2.96',
  suggested_bar_count: 96,
  actual_bar_count: 96,
  actual_purchase_quantity: null,
  quantity_difference_reason: '',
  supplier_id: 'supplier-1',
  delivery_date: '2026-10-08',
  unit_price: null,
  source_unit_text: '米'
} as unknown as Line;

function makeOrder(lines: Array<Partial<Line>>, overrides: Partial<PurchaseOrderDetail> = {}) {
  return {
    id: 'order-1',
    order_number: 'CGDD2026091746',
    status: 'DRAFT',
    status_display: '草稿',
    currency_code: 'CNY',
    product_summary: [],
    lines,
    ...overrides
  } as unknown as PurchaseOrderDetail;
}
const versioned = (data: PurchaseOrderDetail, etag = 'version-1') => ({ data, etag });
const loadWith = (...args: Parameters<typeof makeOrder>) =>
  vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue(versioned(makeOrder(...args)));
const savedPayload = (call = 0) => vi.mocked(api.updatePurchaseOrder).mock.calls[call][1];

interface PageState {
  order: PurchaseOrderDetail;
  saveChanges: (showSuccess: boolean) => Promise<boolean>;
  confirmAndContinue: () => Promise<void>;
  backToList: () => void;
  openSet: (line: Line) => Promise<void>;
}

let wrapper: VueWrapper;
async function open() {
  wrapper = mount(OrderConfirm, { global: { plugins: [ElementPlus], stubs: { ElDatePicker: true } } });
  await flushPromises();
  return wrapper.vm as unknown as PageState;
}

/** 只挂状态，用来检查界面上看不到的加载过程 */
function openState() {
  let current!: ReturnType<typeof useOrderConfirm>;
  wrapper = mount(
    defineComponent({
      setup() {
        current = useOrderConfirm();
        return () => null;
      }
    })
  );
  return reactive(current);
}
const units = () => wrapper.findAll('.el-input-group__append').map(node => node.text());

beforeEach(() => {
  vi.clearAllMocks();
  state.denied = [];
  state.route = reactive({ params: { id: 'order-1' } });
  vi.mocked(api.fetchPurchaseOrderSupplierOptions).mockResolvedValue({ suppliers: [] });
  loadWith([meterPipe]);
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

describe('采购订单确认校验', () => {
  it('重开草稿保留手填套数与独立采购数量，拆开后要求分别报价', async () => {
    const pricing = { anchor_id: 'stock-1', quantity: 1500, unit_price: '5.0000' };
    const base = {
      ...meterPipe,
      raw_bar_length_m: null,
      actual_bar_count: null,
      set_pricing: pricing,
      delivery_date: '2026-11-28'
    };
    loadWith(
      [
        { ...base, id: 'line-1', purchase_group_line_id: 'stock-1', actual_purchase_quantity: '3200' },
        { ...base, id: 'line-2', purchase_group_line_id: 'stock-2', actual_purchase_quantity: '1600.1234' }
      ],
      { purchase_group_id: 'g' }
    );
    const page = await open();
    expect(wrapper.get('[data-testid="confirm-total"]').text()).toBe('¥ 7,500.00');
    expect(page.order.lines.map(lineAmount)).toEqual(['7,500.00', '—']);
    expect(confirmationErrors(page.order)).toEqual([]);
    expect(updatePayload(page.order).lines[1]).toMatchObject({
      actual_purchase_quantity: '1600.1234',
      unit_price: null,
      set_pricing: pricing
    });

    await page.openSet(page.order.lines[0]);
    await flushPromises();
    wrapper
      .getComponent(PurchaseSetPricingDialog)
      .vm.$emit('apply', { anchorId: 'stock-1', members: [], pricing: null, supplierId: null, deliveryDate: '' });
    await flushPromises();
    expect(wrapper.findComponent(PurchaseSetPricingDialog).exists()).toBe(false);
    expect(confirmationErrors(page.order)).toEqual(['第 1 行缺少：采购单价', '第 1 行缺少：采购单价']);
    page.order.lines[0].unit_price = '2';
    page.order.lines[1].unit_price = '3';
    expect(confirmationErrors(page.order)).toEqual([]);
    expect(updatePayload(page.order).lines).toHaveLength(2);
    expect(updatePayload(page.order).lines.every(line => line.set_pricing === null)).toBe(true);
  });

  it('按重量的管材保留四位重量输入，修改后按重量计价并保存且不发送旧根数', async () => {
    const weightLine = {
      ...meterPipe,
      section_type: 'PROFILE',
      source_unit_text: 'KG',
      actual_purchase_quantity: '284.16',
      actual_purchase_weight_kg: '12.3456',
      suggested_purchase_weight_kg: '25.5',
      raw_bar_weight_kg: '2.5',
      unit_price: '2'
    };
    loadWith([weightLine]);
    const page = await open();
    const input = wrapper.get<HTMLInputElement>('input[aria-label="第 1 行实际采购重量（kg）"]');
    expect(input.element.value).toBe('12.3456');
    await input.setValue('14.5678');
    await input.trigger('blur');
    expect(page.order.lines[0].actual_purchase_quantity).toBe('14.5678');
    expect(amountScaled(page.order.lines[0])).toBe(291356n);
    expect(wrapper.get('[data-testid="confirm-total"]').text()).toBe('¥ 29.14');
    expect(confirmationErrors(page.order)).toEqual([]);
    expect(units()).toContain('元/kg');
    expect(wrapper.text()).not.toMatch(/根|284.16 米/);

    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(makeOrder([weightLine]), 'version-2'));
    expect(await page.saveChanges(false)).toBe(true);
    expect(savedPayload().lines[0]).toMatchObject({
      actual_purchase_quantity: '14.5678',
      actual_purchase_weight_kg: '14.5678'
    });
    expect(savedPayload().lines[0]).not.toHaveProperty('actual_bar_count');
  });

  it('打样未填齐草稿从计算快照恢复单根参数和重量，修改与清空均准确提交', async () => {
    loadWith(
      [
        {
          ...meterPipe,
          section_type: 'PROFILE',
          source_unit_text: 'KG',
          required_quantity: null,
          raw_bar_length_m: null,
          raw_bar_weight_kg: null,
          actual_bar_count: null,
          actual_purchase_quantity: null,
          actual_purchase_weight_kg: null,
          unit_price: '2',
          calculation_snapshot: {
            schema_version: 4,
            measurement_unit: 'kg',
            shortage_meters: '12',
            raw_bar_length_m: '6',
            raw_bar_weight_kg: '2.5',
            actual_purchase_weight_kg: '12.3456'
          }
        }
      ],
      { source_type: 'SAMPLE' }
    );
    const page = await open();
    expect(page.order.lines[0]).toMatchObject({
      raw_bar_length_m: '6',
      raw_bar_weight_kg: '2.5',
      actual_purchase_quantity: '12.3456'
    });
    expect(confirmationErrors(page.order)).toEqual([]);

    await wrapper.get('[aria-label="修改管材单根参数"]').trigger('click');
    await flushPromises();
    const field = (label: string) =>
      wrapper.findAllComponents(ElInput).find(input => input.props('ariaLabel') === label)!;
    await field('采购每根长度（米）').get('input').setValue('3.05');
    await field('采购每根标准重量（kg）').get('input').setValue('3');
    expect(wrapper.get('.suggested-quantity').text()).toBe('12 kg');

    vi.mocked(api.updatePurchaseOrder).mockImplementation(async () =>
      versioned(makeOrder(page.order.lines, { source_type: 'SAMPLE' }), 'version-2')
    );
    expect(await page.saveChanges(false)).toBe(true);
    expect(savedPayload().lines[0]).toMatchObject({
      raw_bar_length_m: '3.05',
      raw_bar_weight_kg: '3',
      actual_purchase_quantity: '12.3456'
    });
    expect(savedPayload().lines[0]).not.toHaveProperty('actual_bar_count');
    expect(savedPayload().lines[0]).not.toHaveProperty('actual_purchase_weight_kg');

    page.order.lines[0].raw_bar_length_m = null;
    page.order.lines[0].raw_bar_weight_kg = null;
    expect(confirmationErrors(page.order)[0]).toContain('有效每根长度');
    expect(confirmationErrors(page.order)[0]).toContain('有效每根标准重量');
    expect(await page.saveChanges(false)).toBe(true);
    expect(savedPayload(1).lines[0]).toMatchObject({
      raw_bar_length_m: null,
      raw_bar_weight_kg: null,
      actual_purchase_quantity: '12.3456'
    });
  });

  it('只提示真正缺少的字段，并在点击确认时弹窗', async () => {
    const alert = vi.spyOn(ElMessageBox, 'alert').mockResolvedValue('confirm' as never);
    const page = await open();
    expect(confirmationErrors(page.order)).toEqual(['第 1 行缺少：采购单价']);
    await page.confirmAndContinue();
    expect(alert).toHaveBeenCalledTimes(1);
    expect(alert.mock.calls[0]?.[1]).toBe('请完善采购信息');
    expect(api.updatePurchaseOrder).not.toHaveBeenCalled();
    expect(api.confirmVersionedPurchaseOrder).not.toHaveBeenCalled();
  });

  it('非人民币订单和空明细不能确认', () => {
    expect(confirmationErrors(makeOrder([], { currency_code: 'USD' }))).toEqual([
      '采购明细为空，请返回补充明细。',
      '采购金额单位固定为元，当前采购订单不是人民币。'
    ]);
  });

  it('按米管材的单价按元每米显示，数量由根数换算成米', async () => {
    await open();
    expect(units()).toContain('元/米');
    expect(wrapper.text()).not.toContain('元/kg');
    expect(wrapper.get<HTMLInputElement>('input[aria-label="实际采购数量（米）"]').element.value).toBe('284.16');
    expect(wrapper.get('.suggested-quantity').text()).not.toContain('根');
  });

  it('按米管材保持米单价，非整根米数不保存也不取整', async () => {
    const page = await open();
    const input = wrapper.get('input[aria-label="实际采购数量（米）"]');
    await input.setValue('5');
    expect(confirmationErrors(page.order).join(' ')).toContain('每根长度的整数倍');
    expect(await page.saveChanges(false)).toBe(false);
    expect(api.updatePurchaseOrder).not.toHaveBeenCalled();
    await input.setValue('5.92');
    page.order.lines[0].unit_price = '2';
    expect(page.order.lines[0].actual_bar_count).toBe('2');
    expect(amountScaled(page.order.lines[0])).toBe(118400n);
    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(page.order, 'version-2'));
    expect(await page.saveChanges(false)).toBe(true);
    expect(savedPayload().lines[0]).toMatchObject({ actual_bar_count: '2', actual_purchase_quantity: null });
  });

  it('保存时不回传已经隐藏的历史差异原因', async () => {
    const page = await open();
    page.order.lines[0].quantity_difference_reason = '历史记录';
    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(page.order, 'version-2'));
    expect(await page.saveChanges(false)).toBe(true);
    expect(savedPayload().lines[0]).not.toHaveProperty('quantity_difference_reason');
  });

  it.each(['SAMPLE', 'PRODUCTION'] as const)('%s 管材再次保存保留对应的根数和长度', async sourceType => {
    const page = await open();
    page.order.source_type = sourceType;
    page.order.lines[0].actual_bar_count = 4;
    page.order.lines[0].raw_bar_length_m = '3.05';
    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(page.order, 'version-2'));
    expect(await page.saveChanges(false)).toBe(true);
    expect(vi.mocked(api.updatePurchaseOrder).mock.calls[0][2]).toBe('version-1');
    expect(savedPayload().lines[0]).toMatchObject({ actual_bar_count: 4, actual_purchase_quantity: null });
    if (sourceType === 'SAMPLE') expect(savedPayload().lines[0]).toHaveProperty('raw_bar_length_m', '3.05');
    else expect(savedPayload().lines[0]).not.toHaveProperty('raw_bar_length_m');
  });

  it.each(['个', '片'])('五金实际重量改变时不显示%s参考，金额仍按重量', async unit => {
    const snapshot = {
      measurement_kind: 'HARDWARE_WEIGHT',
      hardware_quantity_unit: unit,
      hardware_unit_weight_kg: '0.00396000'
    };
    loadWith(
      [
        {
          ...meterPipe,
          part_name: '铆钉',
          section_type: 'ACCESSORY',
          section_title: '五金件',
          source_unit_text: 'KG',
          actual_purchase_quantity: '3.96',
          unit_price: '8.5',
          raw_bar_length_m: null,
          calculation_snapshot: snapshot
        }
      ],
      { source_type: 'PRODUCTION' }
    );
    const page = await open();
    await wrapper.get('[aria-label="第 1 行实际采购重量（kg）"]').setValue('4');
    expect(wrapper.text()).not.toContain('（参考）');
    expect(wrapper.get('.line-amount').text()).toBe('34.00');
    expect(page.order.lines[0].calculation_snapshot).toEqual(snapshot);
  });

  it('保存并确认后直接进入该订单供应商采购表', async () => {
    const priced = { ...meterPipe, unit_price: '2' };
    loadWith([priced]);
    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(makeOrder([priced]), 'version-2'));
    vi.mocked(api.confirmVersionedPurchaseOrder).mockResolvedValue(
      versioned(makeOrder([priced], { status: 'SUBMITTED' }), 'version-3')
    );
    const ask = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    ask.mockResolvedValue('confirm' as never);
    const page = await open();
    await page.confirmAndContinue();
    expect(api.confirmVersionedPurchaseOrder).not.toHaveBeenCalled();
    expect(state.push).not.toHaveBeenCalled();

    await page.confirmAndContinue();
    expect(api.confirmVersionedPurchaseOrder).toHaveBeenCalledExactlyOnceWith('order-1');
    expect(vi.mocked(api.updatePurchaseOrder).mock.calls.map(call => call[2])).toEqual(['version-1', 'version-2']);
    expect(state.push).toHaveBeenCalledExactlyOnceWith({
      name: 'supplier-purchase-sheets',
      query: { purchase_order_id: 'order-1' }
    });
  });

  it('没有确认权限时可以保存草稿，不能确认采购', async () => {
    state.denied = ['procurement.submit_purchaseorder'];
    await open();
    const footerButton = (text: string) =>
      wrapper.findAll<HTMLButtonElement>('footer button').find(item => item.text() === text)!;
    expect(footerButton('保存修改').element.disabled).toBe(false);
    expect(footerButton('确认采购').element.disabled).toBe(true);
  });
});

describe('采购需求批次', () => {
  const purchase = (lines: Array<Partial<Line>>) =>
    makeOrder(lines, { purchase_group_id: 'group-1', batch_type: 'NORMAL' });

  it('草稿已有套餐直接编辑，新增套餐首次读取所选产品的订单数量', async () => {
    const pricing = { anchor_id: 'a', quantity: 17, unit_price: '3' };
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue(
      versioned(
        purchase([
          {
            ...meterPipe,
            raw_bar_length_m: null,
            purchase_group_line_id: 'a',
            actual_purchase_quantity: '500',
            set_pricing: pricing
          },
          {
            ...meterPipe,
            id: 'line-2',
            raw_bar_length_m: null,
            purchase_group_line_id: 'b',
            actual_purchase_quantity: '350'
          }
        ])
      )
    );
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({
      data: { products: [{ order_quantity: '240.0000' }, { order_quantity: '360' }] },
      etag: 'parent-v2'
    } as never);
    const page = await open();
    await page.openSet(page.order.lines[0]);
    await flushPromises();
    const dialog = () => wrapper.getComponent(PurchaseSetPricingDialog);
    expect(dialog().props('source').set_pricing).toEqual(pricing);
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled();

    await page.openSet(page.order.lines[1]);
    await flushPromises();
    expect(dialog().props('defaultQuantity')).toBe('600');
    await page.openSet(page.order.lines[1]);
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledTimes(1);
  });

  it('编辑草稿只传原批次行和类型，返回时回到采购需求', async () => {
    const line = { ...meterPipe, id: 'existing-line', raw_bar_length_m: null, actual_purchase_quantity: '150' };
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue(versioned(purchase([line])));
    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(purchase([line]), 'version-2'));
    const page = await open();
    page.order.batch_type = 'SUPPLEMENT';
    await page.saveChanges(true);
    expect(api.updatePurchaseOrder).toHaveBeenCalledWith(
      'order-1',
      expect.objectContaining({ batch_type: 'SUPPLEMENT', lines: [expect.objectContaining({ id: 'existing-line' })] }),
      'version-1'
    );
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled();
    page.backToList();
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } });
    page.order.purchase_group_id = null;
    page.backToList();
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-orders', query: { view: 'orders' } });
  });
});

describe('填 0 表示本批不买', () => {
  const base = {
    ...meterPipe,
    raw_bar_length_m: null,
    actual_bar_count: null,
    source_unit_text: '个'
  } as Partial<Line>;
  const buy = { ...base, id: 'buy', line_number: 1, actual_purchase_quantity: '0.0040', unit_price: '2' };
  const noQuantity = {
    ...base,
    id: 'no-quantity',
    line_number: 2,
    actual_purchase_quantity: '5',
    unit_price: '3',
    supplier_id: 'supplier-2',
    delivery_date: null
  };
  const noPrice = { ...noQuantity, id: 'no-price', line_number: 3, unit_price: '0.0000' };
  const draft = (lines: Array<Partial<Line>>, overrides: Partial<PurchaseOrderDetail> = {}) =>
    makeOrder(lines, { purchase_group_id: 'g', ...overrides });
  const quantityInput = (lineNumber: number) => wrapper.get(`input[aria-label="第 ${lineNumber} 行实际采购数量"]`);

  it('先说明跳过几项，取消时什么都不保存，确认后只提交要买的行', async () => {
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue(versioned(draft([buy, noQuantity, noPrice])));
    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(draft([buy]), 'version-2'));
    vi.mocked(api.confirmVersionedPurchaseOrder).mockResolvedValue(
      versioned(draft([buy], { status: 'SUBMITTED' }), 'version-3')
    );
    const ask = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    ask.mockResolvedValue('confirm' as never);
    const page = await open();
    await quantityInput(2).setValue('0');
    expect(wrapper.findAll('.line-amount').map(node => node.text())).toEqual(['0.01', '本批不买', '本批不买']);
    expect(wrapper.text()).toContain('已选供应商 1 家');
    expect(confirmationErrors(page.order)).toEqual([]);

    await page.confirmAndContinue();
    expect(ask.mock.calls[0]?.[0]).toContain('本批将跳过 2 项材料。');
    expect(api.updatePurchaseOrder).not.toHaveBeenCalled();
    expect(page.order.lines).toHaveLength(3);

    await page.confirmAndContinue();
    expect(ask).toHaveBeenCalledTimes(2);
    expect(api.updatePurchaseOrder).toHaveBeenCalledTimes(1);
    expect(savedPayload()).toMatchObject({ skipped_line_ids: ['no-quantity', 'no-price'] });
    expect(savedPayload().lines).toEqual([expect.objectContaining({ id: 'buy', actual_purchase_quantity: '0.004' })]);
    expect(api.confirmVersionedPurchaseOrder).toHaveBeenCalledExactlyOnceWith('order-1');
  });

  it('留空仍提示缺少，不当成不买', () => {
    const blank = { ...buy, actual_purchase_quantity: null, unit_price: '' };
    expect(confirmationErrors(draft([buy, { ...blank, line_number: 2 }]))).toEqual([
      '第 2 行缺少：实际采购数量、采购单价'
    ]);
    expect(updatePayload(draft([blank])).skipped_line_ids).toBeUndefined();
  });

  it('很小的数量不会被四舍五入成 0 而误删', async () => {
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue(versioned(draft([buy])));
    const page = await open();
    expect(page.order.lines[0].actual_purchase_quantity).toBe('0.004');
    await quantityInput(1).setValue('0.00001');
    await quantityInput(1).trigger('blur');
    expect(updatePayload(page.order).skipped_line_ids).toBeUndefined();
  });

  it('按米管材填 0 可以直接保存修改，不报整根错误', async () => {
    const pipe = { ...meterPipe, id: 'pipe', line_number: 2, unit_price: '2' };
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue(versioned(draft([buy, pipe])));
    vi.mocked(api.updatePurchaseOrder).mockResolvedValue(versioned(draft([buy]), 'version-2'));
    const page = await open();
    await wrapper.get('input[aria-label="实际采购数量（米）"]').setValue('0');
    expect(await page.saveChanges(true)).toBe(true);
    expect(savedPayload()).toMatchObject({ skipped_line_ids: ['pipe'], lines: [{ id: 'buy' }] });
  });

  it('全部填 0 时不能保存也不能确认', async () => {
    vi.spyOn(ElMessageBox, 'alert').mockResolvedValue('confirm' as never);
    vi.mocked(api.fetchVersionedPurchaseOrder).mockResolvedValue(versioned(draft([noPrice])));
    const page = await open();
    expect(confirmationErrors(page.order)).toEqual(['本批至少要采购一项材料。']);
    expect(await page.saveChanges(true)).toBe(false);
    await page.confirmAndContinue();
    expect(api.updatePurchaseOrder).not.toHaveBeenCalled();
  });

  it('打样采购、已确认的订单和套餐材料不能跳过', () => {
    const zero = { ...buy, actual_purchase_quantity: '0' };
    const pricing = { anchor_id: 'stock-1', quantity: 10, unit_price: '5' };
    const missing = ['第 1 行缺少：实际采购数量'];
    expect(confirmationErrors(makeOrder([zero]))).toEqual(missing);
    expect(confirmationErrors(draft([zero], { status: 'SUBMITTED' }))).toEqual(missing);
    expect(confirmationErrors(draft([{ ...zero, set_pricing: pricing }]))).toEqual(missing);
  });
});

describe('订单与供应商分开加载', () => {
  it('慢供应商不拖住订单显示，期间不能保存', async () => {
    vi.mocked(api.fetchPurchaseOrderSupplierOptions).mockReturnValue(new Promise(() => {}));
    const page = openState();
    await flushPromises();
    expect(page.order?.id).toBe('order-1');
    expect(page.etag).toBe('version-1');
    expect(page.loading).toBe(false);
    expect(page.optionsLoading).toBe(true);
    expect(await page.saveChanges()).toBe(false);
    expect(api.updatePurchaseOrder).not.toHaveBeenCalled();
  });

  it('供应商失败不隐藏订单，重试不覆盖编辑内容和版本', async () => {
    vi.mocked(api.fetchPurchaseOrderSupplierOptions).mockRejectedValueOnce(new Error('失败'));
    const page = openState();
    await flushPromises();
    expect(page.order?.id).toBe('order-1');
    expect(page.optionsReady).toBe(false);
    expect(page.optionsError).toBe('供应商选项加载失败，请重试。');
    page.order!.lines[0].unit_price = '2.5';
    await page.loadOptions();
    expect(page.optionsReady).toBe(true);
    expect(page.optionsError).toBe('');
    expect(page.order!.lines[0].unit_price).toBe('2.5');
    expect(page.etag).toBe('version-1');
    expect(api.fetchVersionedPurchaseOrder).toHaveBeenCalledTimes(1);
  });

  it('旧请求和离开页面后才返回的结果不能覆盖当前数据', async () => {
    const page = openState();
    await flushPromises();
    let finishOrder!: (value: ReturnType<typeof versioned>) => void;
    const pending = () =>
      new Promise<ReturnType<typeof versioned>>(resolve => {
        finishOrder = resolve;
      });
    vi.mocked(api.fetchVersionedPurchaseOrder)
      .mockReturnValueOnce(pending())
      .mockResolvedValueOnce(versioned(makeOrder([], { id: 'order-2' }), 'version-2'));
    const old = page.loadOrder();
    await page.loadOrder();
    finishOrder(versioned(makeOrder([])));
    await old;
    expect(page.order?.id).toBe('order-2');
    expect(page.etag).toBe('version-2');

    let finishOptions!: (value: { suppliers: [] }) => void;
    vi.mocked(api.fetchPurchaseOrderSupplierOptions).mockReturnValueOnce(
      new Promise(resolve => {
        finishOptions = resolve;
      })
    );
    vi.mocked(api.fetchVersionedPurchaseOrder).mockReturnValueOnce(pending());
    const late = [page.loadOrder(), page.loadOptions()];
    wrapper.unmount();
    finishOrder(versioned(makeOrder([]), 'late-version'));
    finishOptions({ suppliers: [] });
    await Promise.all(late);
    expect(page.order).toBeNull();
    expect(page.etag).toBe('');
    expect(page.optionsReady).toBe(false);
  });

  it('同一页面切到另一张订单时重新加载', async () => {
    openState();
    await flushPromises();
    state.route.params.id = 'order-2';
    await flushPromises();
    expect(vi.mocked(api.fetchVersionedPurchaseOrder).mock.calls).toEqual([['order-1'], ['order-2']]);
  });
});

describe('物料属性', () => {
  const tube = {
    id: 'line-1',
    part_name: '铁管',
    specification: '20*20',
    material: '铁',
    raw_material: '铁',
    product_color: '蓝色',
    color: '蓝色',
    source_unit_text: '米',
    required_quantity: '12',
    actual_purchase_quantity: '12',
    unit_price: '2',
    material_selection_snapshot: {
      schema_version: 1,
      name: '铁管',
      template_key: 'TUBE',
      unit_name: '根',
      attributes: { shape: '方管', section_size: '20*20', thickness: '2.0', material: '铁', color: '蓝色' }
    }
  } as unknown as Partial<Line>;

  it('管材显示品名、材质、形状和带壁厚的规格，移到这一行可查看完整属性', async () => {
    loadWith([tube], { source_type: 'SAMPLE' });
    wrapper = mount(OrderConfirm, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          ElDatePicker: true,
          ElTooltip: {
            props: ['visible'],
            template: '<div><slot /><div v-if="visible"><slot name="content" /></div></div>'
          }
        }
      }
    });
    await flushPromises();
    const headers = wrapper.findAll('.el-table__header th').map(cell => cell.text());
    expect(headers).not.toContain('厚度');
    const cells = wrapper.findAll('.el-table__body tbody tr td');
    const cell = (label: string) => cells[headers.indexOf(label)];
    expect(cell('物料信息').text()).toBe('铁管 + 铁 + 方管');
    expect(cell('规格').text()).toBe('20*20*2.0');
    expect(cell('颜色').text()).toBe('蓝色');
    expect(wrapper.find('.material-attributes').exists()).toBe(false);
    await cell('物料信息').trigger('mouseenter');
    const attributes = wrapper.findAll('.material-attributes > div').map(field => field.text());
    expect(attributes).toEqual(expect.arrayContaining(['规格20*20', '厚度2.0', '材质铁', '颜色蓝色']));
    await wrapper.get('.confirm-lines').trigger('mouseleave');
    expect(wrapper.find('.material-attributes').exists()).toBe(false);
    expect(api.updatePurchaseOrder).not.toHaveBeenCalled();
  });

  it('历史管材优先取截面尺寸，已写入规格的壁厚只显示一次', () => {
    const history = {
      section_type_snapshot: 'PROFILE',
      part_name_snapshot: '交叉管',
      specification_snapshot: 'Φ22*0.80',
      material_snapshot: '铁-硬管',
      material_attributes_snapshot: {
        fields: [
          { key: 'tube_shape', label: '形状', value: '上圆管' },
          { key: 'tube_thickness', label: '壁厚', value: '0.8' }
        ]
      }
    };
    expect(purchaseMaterialName(history)).toBe('交叉管 + 铁-硬管 + 上圆管');
    expect(purchaseMaterialSpecification(history)).toBe('Φ22*0.80');
    history.material_attributes_snapshot.fields.push({ key: 'tube_diameter', label: '截面尺寸', value: '25*15' });
    expect(purchaseMaterialSpecification(history)).toBe('25*15*0.8');
  });
});

it('加载失败时说明原因并可以返回', async () => {
  vi.mocked(api.fetchVersionedPurchaseOrder).mockRejectedValue({
    isAxiosError: true,
    response: { status: 404, data: { detail: '采购订单不存在。' } }
  });
  await open();
  expect(wrapper.get('[role="alert"]').text()).toContain('采购订单不存在。');
  await wrapper
    .findAll('button')
    .find(item => item.text() === '返回列表')!
    .trigger('click');
  expect(state.push).toHaveBeenCalledWith({ name: 'purchase-orders', query: { view: 'orders' } });
});
