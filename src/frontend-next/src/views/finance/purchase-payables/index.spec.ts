import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  confirmPurchasePayable,
  fetchPurchasePayable,
  fetchPurchasePayableFilterOptions,
  fetchPurchasePayableLines,
  priceLegacyPurchasePackage,
  updatePurchasePayablePricing
} from '@/api/financePurchasePayables';
import { listManualPayables } from '@/api/financeManualPayables';
import { listHistoricalPayables } from '@/api/financeHistoricalPayables';
import type { PurchasePayable, PurchasePayableListLine } from '@/types/financePurchasePayables';
import { findButton, mountFinance } from '../shared/spec-support';
import FinancePurchasePayablesView from './index.vue';

const state = vi.hoisted(() => ({ allowed: true, query: '' }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { is_superuser: false }, hasPermission: () => state.allowed })
}));
vi.mock('@/api/financeManualPayables', () => ({
  listManualPayables: vi.fn(),
  manualOptions: vi.fn().mockResolvedValue({ suppliers: [], factories: [] })
}));
vi.mock('@/api/financeHistoricalPayables', () => ({ listHistoricalPayables: vi.fn() }));
vi.mock('@/api/financePurchasePayables', () => ({
  fetchPurchasePayableLines: vi.fn(),
  fetchPurchasePayableFilterOptions: vi.fn(),
  fetchPurchasePayable: vi.fn(),
  priceLegacyPurchasePackage: vi.fn(),
  updatePurchasePayablePricing: vi.fn(),
  confirmPurchasePayable: vi.fn(),
  voidPurchasePayable: vi.fn()
}));

const line: PurchasePayableListLine = {
  line_id: 'line-1',
  payable_id: 'payable-1',
  payable_number: 'CGYF001',
  supplier_id: 'supplier-1',
  supplier_name: '测试供应商',
  part_name: '测试管材',
  material: '铁',
  specification: '20×1',
  inbound_number: 'RK001',
  purchase_order_number: 'CG001',
  inbound_date: '2026-11-01',
  source_unit_text_snapshot: 'KG',
  accepted_quantity: '999.0000',
  settlement_quantity: '95.0000',
  accepted_weight_kg: '95.0000',
  production_task_number: 'HT-TEST-1',
  color: '黑色',
  quantity_review: null,
  receipt_sources: [],
  package: null,
  legacy_package: false,
  package_summary: null,
  received_quantity: '100.0000',
  return_quantity: '5.0000',
  received_weight_kg: '100.0000',
  return_weight_kg: '5.0000',
  reference_unit_price: '2.5000',
  unit_price: null,
  price_unit_text: '',
  currency_code: 'CNY',
  amount: null,
  price_source: '',
  price_remark: '',
  price_confirmed_by_name: '',
  price_confirmed_at: null,
  status: 'WAITING_PRICE',
  status_display: '待核价'
};
const detail: PurchasePayable = {
  id: line.payable_id,
  number: line.payable_number,
  status: line.status,
  supplier_name: line.supplier_name,
  purchase_order_number: line.purchase_order_number,
  inbound_number: line.inbound_number,
  inbound_date: line.inbound_date,
  payment_term_id: null,
  payment_term_months: null,
  due_month: null,
  amount: null,
  price_complete: false,
  tax_mode: null,
  freight_mode: null,
  blocked_reason: '尚有明细待确认价格。',
  created_at: '',
  updated_at: '',
  confirmed_at: null,
  confirmed_by: null,
  voided_at: null,
  etag: '"v1"',
  can_price: true,
  can_sync_packages: false,
  can_confirm: false,
  can_void: true,
  lines: [line]
};
const windowStub = {
  props: { modelValue: Boolean, fullscreen: Boolean, edgeToEdge: Boolean },
  emits: ['update:modelValue'],
  template:
    '<div v-if="modelValue" class="dialog-test" :data-fullscreen="fullscreen && edgeToEdge"><button type="button" class="dialog-close" @click="$emit(\'update:modelValue\', false)">关闭窗口</button><slot/><slot name="footer"/></div>'
};
let router: Awaited<ReturnType<typeof mountFinance>>['router'];
async function setup() {
  const mounted = await mountFinance(FinancePurchasePayablesView, {
    url: `/list${state.query}`,
    names: ['finance-supplier-ledger'],
    stubs: { AppWindowDialog: windowStub }
  });
  router = mounted.router;
  return mounted.wrapper;
}
const button = (w: VueWrapper, label: string) => findButton(w, label)!;
const openButton = (w: VueWrapper) => w.findAll('button').find(item => item.text().startsWith('打开所选'))!;
const rowChecks = (w: VueWrapper) =>
  w.findAll<HTMLInputElement>('.payable-table .el-table__body input[type="checkbox"]');
/** 业务列标题：去掉首列勾选和末列操作 */
const listHeadings = (w: VueWrapper) =>
  w
    .findAll('.payable-table .el-table__header th')
    .map(cell => cell.text())
    .slice(1, -1);
const listCells = (w: VueWrapper, row = 0) =>
  w.findAll('.payable-table .el-table__body tr')[row]!.findAll('td').slice(1, -1);
async function openRows(w: VueWrapper, ...indices: number[]) {
  const checks = rowChecks(w);
  for (const index of indices) await checks[index]!.setValue(true);
  await openButton(w).trigger('click');
  await flushPromises();
}

describe('采购应付物料明细列表', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.allowed = true;
    state.query = '';
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [line],
      meta: { page: 1, page_size: 20, total: 41, total_pages: 3 },
      status_counts: {
        WAITING_PRICE: 40,
        WAITING_FINANCE_CONFIRM: 1,
        WAITING_PAYMENT: 2,
        PARTIALLY_PAID: 0,
        PAID: 0,
        VOID: 1
      }
    });
    vi.mocked(fetchPurchasePayableFilterOptions).mockResolvedValue({
      suppliers: [{ id: 'supplier-1', name: '测试供应商', number: 'GYS001' }],
      material_sections: [
        { key: 'TUBE', label: '管材' },
        { key: 'PLASTIC', label: '塑料件' }
      ]
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue(detail);
    vi.mocked(updatePurchasePayablePricing).mockResolvedValue(detail);
  });

  it('财务从采购应付进入手录，直接打开手录不依赖仓库列表', async () => {
    const warehouse = await setup();
    try {
      await flushPromises();
      await button(warehouse, '财务手录').trigger('click');
      await flushPromises();
      expect(warehouse.find('.dialog-test input[aria-label="品名"]').exists()).toBe(true);
      expect(warehouse.find('.payable-table').exists()).toBe(true);
      expect(router.currentRoute.value.fullPath).toBe(`/list${state.query}`);
    } finally {
      warehouse.unmount();
    }

    state.query = '?source=manual';
    vi.mocked(fetchPurchasePayableLines).mockClear();
    vi.mocked(listManualPayables).mockResolvedValue({ data: [], meta: { total: 0, page_size: 20 } });
    const manual = await setup();
    try {
      await flushPromises();
      expect(manual.find('input[aria-label="查询手录应付"]').exists()).toBe(true);
      expect(listManualPayables).toHaveBeenCalledOnce();
      expect(fetchPurchasePayableLines).not.toHaveBeenCalled();
    } finally {
      manual.unmount();
    }
  });

  it('按来源查历史货款及合计，保护原金额并隔开付款操作', async () => {
    const main = await setup();
    try {
      await flushPromises();
      await button(main, '历史货款').trigger('click');
      expect(main.find('.history-sheet').exists()).toBe(true);
      expect(main.get('h1').text()).toBe('采购应付');
      expect(router.currentRoute.value.fullPath).toBe(`/list${state.query}`);
      await button(main, '仓库收货').trigger('click');
      expect(main.find('.history-sheet').exists()).toBe(false);
    } finally {
      main.unmount();
    }

    state.query = '?source=historical';
    vi.mocked(fetchPurchasePayableLines).mockClear();
    vi.mocked(listHistoricalPayables).mockResolvedValue({
      data: [
        {
          id: '历史行',
          party_name: '甲加工厂',
          business_date: '2026-04-08',
          document_number: '原单170',
          task_number: 'HT170',
          item_name: '管材',
          specification: '直管',
          quantity: '10',
          unit_price: '2.25',
          amount: '22.50059',
          source_row: 17,
          price_basis: 'AA'
        }
      ],
      meta: { page: 1, page_size: 50, total: 1, party_count: 1, amount_total: '22.50' }
    });
    const history = await setup();
    try {
      await flushPromises();
      expect(listHistoricalPayables).toHaveBeenCalledWith(1, '', expect.any(AbortSignal), false);
      expect(fetchPurchasePayableLines).not.toHaveBeenCalled();
      expect(listManualPayables).not.toHaveBeenCalled();
      for (const label of ['甲加工厂', '原单170', 'HT170', '22.50059', '整单计价', '1 家往来单位 · 1 行']) {
        expect(history.text()).toContain(label);
      }
      expect(history.get('.history-total').text()).toBe('历史货款合计（元）22.50');
      expect(history.text()).not.toContain('待付款');
      expect(history.text()).not.toContain('确认应付');
      await history.get('input[aria-label="查询历史货款"]').setValue('  HT170  ');
      await history.get('form').trigger('submit');
      await flushPromises();
      expect(listHistoricalPayables).toHaveBeenLastCalledWith(1, 'HT170', expect.any(AbortSignal), false);
      expect(history.get('.history-total').text()).toBe('查询合计（元）22.50');
      await button(history, '仓库收货').trigger('click');
      expect(history.find('.history-sheet').exists()).toBe(false);
      expect(router.currentRoute.value.fullPath).toBe(`/list${state.query}`);
    } finally {
      history.unmount();
    }

    state.allowed = false;
    vi.mocked(listHistoricalPayables).mockClear();
    const restricted = await setup();
    try {
      await flushPromises();
      expect(restricted.text()).toContain('没有采购应付查看权限');
      expect(listHistoricalPayables).not.toHaveBeenCalled();
    } finally {
      restricted.unmount();
    }
  });

  it('主表展示物料、收货数量、参考单价和应付状态，隐藏核价过程列', async () => {
    const w = await setup();
    try {
      await flushPromises();
      const headings = listHeadings(w);
      expect(headings).toEqual([
        '生产任务单号',
        '入库日期',
        '物料信息',
        '规格',
        '颜色',
        '订单数量',
        '实收数量',
        '退货数量',
        '合格数量',
        '采购参考单价',
        '应付金额',
        '应付状态',
        '供应商'
      ]);
      expect(w.text()).not.toContain('核价详情');
      const cells = listCells(w);
      expect(cells[headings.indexOf('实收数量')]?.text()).toBe('100 KG');
      expect(cells[headings.indexOf('退货数量')]?.text()).toBe('5 KG');
      expect(cells[headings.indexOf('合格数量')]?.text()).toBe('95 KG');
      for (const text of ['测试管材 + 铁', '20×1', '95', '采购参考单价', '2.50 元', '待确认', 'HT-TEST-1', '黑色'])
        expect(w.text()).toContain(text);
      for (const text of ['CNY', 'CG001', 'RK001']) expect(w.text()).not.toContain(text);
      expect(w.text()).not.toContain('999');
      expect(fetchPurchasePayableLines).toHaveBeenCalledWith(
        { status: 'WAITING_PRICE', page: 1, page_size: 50 },
        expect.any(AbortSignal)
      );
    } finally {
      w.unmount();
    }
  });

  it('含税和运费口径留空也能在核对后确认应付，转为待付款', async () => {
    const confirmedLine = { ...line, unit_price: '2.50', amount: '237.50' };
    const waitingFinance = {
      ...detail,
      status: 'WAITING_FINANCE_CONFIRM' as const,
      can_confirm: true,
      tax_mode: null,
      freight_mode: null,
      blocked_reason: null,
      etag: '"after-pricing"',
      lines: [confirmedLine]
    };
    const waitingPayment = {
      ...waitingFinance,
      status: 'WAITING_PAYMENT' as const,
      can_confirm: false,
      can_price: false,
      can_void: false
    };
    vi.mocked(updatePurchasePayablePricing).mockResolvedValue(waitingFinance);
    vi.mocked(confirmPurchasePayable).mockResolvedValue(waitingPayment);
    const confirmDialog = vi
      .spyOn(ElMessageBox, 'confirm')
      .mockResolvedValue('confirm' as Awaited<ReturnType<typeof ElMessageBox.confirm>>);
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0);
      const preview = w.get('.pricing-table');
      expect(preview.text()).toContain('待核对');
      expect(button(w, '确认应付')).toBeUndefined();
      await w.get('input[aria-label="第1行核定单价"]').setValue('2.50');
      await button(w, '核对完成').trigger('click');
      await flushPromises();
      expect(preview.text()).toContain('待财务确认');
      expect(button(w, '确认应付').attributes('disabled')).toBeUndefined();
      expect(w.find('.selection-document').exists()).toBe(false);
      expect(confirmPurchasePayable).not.toHaveBeenCalled();
      await button(w, '确认应付').trigger('click');
      await flushPromises();
      expect(confirmPurchasePayable).toHaveBeenCalledWith('payable-1', '"after-pricing"');
      expect(preview.text()).toContain('待付款');
      expect(button(w, '确认应付')).toBeUndefined();
    } finally {
      w.unmount();
      confirmDialog.mockRestore();
    }
  });

  it('确认提示按供应商列出整张应付单的合计，排除本次不能确认的单据', async () => {
    const alpha = { id: 'supplier-1', name: '甲供应商' };
    const beta = { id: 'supplier-2', name: '乙供应商' };
    const amounts = [
      { supplier: alpha, currency: 'CNY', amount: '100.00' },
      { supplier: beta, currency: 'CNY', amount: '220.00' },
      { supplier: alpha, currency: 'CNY', amount: '25.05' },
      { supplier: alpha, currency: 'USD', amount: '10.00' },
      { supplier: { id: 'supplier-3', name: '丙供应商' }, currency: 'CNY', amount: '99.00' }
    ];
    const payables = amounts.map(({ supplier, currency, amount }, index): PurchasePayable => {
      const id = `payable-${index}`;
      const selectedLine = {
        ...line,
        line_id: `line-${index}`,
        payable_id: id,
        supplier_id: supplier.id,
        supplier_name: supplier.name,
        currency_code: currency,
        unit_price: '2',
        amount: index === 0 ? '30.00' : amount
      };
      const lines =
        index === 0 ? [selectedLine, { ...selectedLine, line_id: 'unselected-line', amount: '70.00' }] : [selectedLine];
      return {
        ...detail,
        id,
        number: `CGYF00${index}`,
        supplier,
        supplier_name: supplier.name,
        currency_code: currency,
        amount,
        status: 'WAITING_FINANCE_CONFIRM',
        can_confirm: index !== 4,
        lines
      };
    });
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: payables.map(payable => payable.lines[0] as PurchasePayableListLine),
      meta: { page: 1, page_size: 20, total: payables.length, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockImplementation(async id => payables.find(payable => payable.id === id)!);
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0, 1, 2, 3, 4);
      await button(w, '确认应付').trigger('click');
      await flushPromises();
      const dialog = document.querySelector('.el-message-box')!;
      const message = dialog.querySelector('.el-message-box__message')!;
      expect([...message.querySelectorAll('li')].map(item => item.textContent?.replace(/\s+/g, ' '))).toEqual([
        '甲供应商 125.05 元 / 10.00 USD',
        '乙供应商 220.00 元'
      ]);
      expect(message.textContent).not.toContain('CGYF');
      const cancel = dialog.querySelector<HTMLButtonElement>('.el-message-box__btns button:not(.el-button--primary)')!;
      cancel.click();
      await flushPromises();
      expect(confirmPurchasePayable).not.toHaveBeenCalled();
    } finally {
      ElMessageBox.close();
      w.unmount();
    }
  });

  it('按供应商分表汇总，套餐只计一次，待定金额单独提示', async () => {
    const parts = ['套件甲', '套件乙'].map((name, index) => ({
      id: `part-${index}`,
      name,
      specification: '',
      color: '',
      unit: '个',
      order_quantity: '10',
      received_quantity: '10',
      return_quantity: '0',
      accepted_quantity: '10',
      missing_quantity: '0',
      batches: [],
      purchase_material: null
    }));
    const setLine: PurchasePayableListLine = {
      ...line,
      supplier_name: '甲供应商',
      amount: '120.00',
      package_summary: {
        name: '测试套餐',
        anchor_component_id: 'part-0',
        order_quantity: '10',
        reference_unit_price: '10',
        reference_amount: '100',
        components: parts
      }
    };
    const known = { ...line, line_id: 'known', supplier_name: '甲供应商', amount: '5.05' };
    const pending = { ...line, line_id: 'pending', supplier_name: '甲供应商', settlement_quantity: null };
    const reference = {
      ...line,
      line_id: 'reference',
      payable_id: 'payable-2',
      supplier_id: 'supplier-2',
      supplier_name: '乙供应商'
    };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [setLine, known, pending, reference],
      meta: { page: 1, page_size: 20, total: 4, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockImplementation(async id => ({
      ...detail,
      id,
      lines: id === reference.payable_id ? [reference] : [setLine, known, pending]
    }));
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 1, 2, 3, 4);
      const sections = w.findAll('.selection-supplier');
      expect(sections.map(section => section.get('h3').text())).toEqual(['甲供应商', '乙供应商']);
      expect(sections.map(section => section.findAll('.pricing-table tbody tr').length)).toEqual([4, 1]);
      const firstTotal = sections[0]!.get('.selection-supplier-total').text();
      expect(firstTotal).toContain('已知金额合计');
      expect(firstTotal).toContain('125.05 元');
      expect(firstTotal).toContain('1 项金额待定');
      const secondTotal = sections[1]!.get('.selection-supplier-total').text();
      expect(secondTotal).toContain('合计金额');
      expect(secondTotal).toContain('237.50 元（含参考）');
      for (const label of ['含税口径', '运费口径', '作废']) expect(w.get('.dialog-test').text()).not.toContain(label);
    } finally {
      w.unmount();
    }
  });

  it('包材整单一口价：列表写整单总价，没到齐显示待到齐；少送了只填谈好的金额', async () => {
    const part = {
      id: 'part-0',
      name: '说明书',
      specification: '',
      color: '',
      unit: '张',
      order_quantity: '4000',
      received_quantity: '3900',
      return_quantity: '0',
      accepted_quantity: '3900',
      missing_quantity: '100',
      batches: [],
      purchase_material: null
    };
    const whole: PurchasePayableListLine = {
      ...line,
      status: 'WAITING_PRICE',
      status_display: '待到齐',
      amount: null,
      unit_price: null,
      accepted_unit: '整单',
      price_unit_text: '',
      source_unit_text_snapshot: '整单',
      settlement_quantity: null,
      package_summary: {
        name: '说明书',
        whole_order: true,
        anchor_component_id: 'part-0',
        order_quantity: '1',
        reference_unit_price: '180.0000',
        reference_amount: '180.00',
        components: [part]
      },
      package: {
        whole_order: true,
        state: 'WAITING_COMPONENTS',
        order_quantity: '1',
        reference_unit_price: '180.0000',
        completed_receipt_date: null,
        settlement_month: null,
        can_close_short: true,
        full_order_received: false,
        short_delivery_reference: '',
        purchase_completion: null,
        historical_payable: false,
        components: [part]
      },
      quantity_review: {
        ...line.quantity_review!,
        settlement_basis: '',
        selection_quantity: null,
        receipt_unit: '整单',
        quantity_known: true,
        selection_required: true
      }
    };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [whole],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, status: 'WAITING_PRICE', lines: [whole] });
    vi.mocked(updatePurchasePayablePricing).mockResolvedValue({ ...detail, lines: [whole] });
    const w = await setup();
    try {
      await flushPromises();
      const list = w.get('.payable-table').text();
      expect(list).toContain('整单 180.00 元');
      expect(list).toContain('待到齐');
      expect(list).toContain('3900 张');
      await openRows(w, 0);
      const basis = w
        .findAllComponents({ name: 'ElSelect' })
        .find(
          item => item.attributes('aria-label')?.includes('结算依据') || item.props('ariaLabel')?.includes('结算依据')
        )!;
      basis.vm.$emit('update:modelValue', 'AGREED');
      basis.vm.$emit('change', 'AGREED');
      await flushPromises();
      expect(w.find('input[aria-label="第1行本次结算数量"]').exists()).toBe(false);
      await w.get('input[aria-label="第1行供应商终交依据"]').setValue('对方确认不补');
      await w.get('input[aria-label="第1行核定单价"]').setValue('150');
      await w
        .findAll('button')
        .find(item => item.text() === '核对完成')!
        .trigger('click');
      await flushPromises();
      expect(vi.mocked(updatePurchasePayablePricing).mock.lastCall).toEqual(
        expect.arrayContaining([
          expect.objectContaining({
            short_delivery_reference: '对方确认不补',
            lines: [
              expect.objectContaining({
                unit_price: '150',
                settlement_basis: 'AGREED',
                selection_quantity: '1',
                price_unit_text: '整单'
              })
            ]
          })
        ])
      );
    } finally {
      w.unmount();
    }
  });

  it('单价保留实际的第三、第四位小数', async () => {
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [
        { ...line, reference_unit_price: '2.5350' },
        { ...line, line_id: 'line-2', reference_unit_price: '2.5001' }
      ],
      meta: { page: 1, page_size: 20, total: 2, total_pages: 1 }
    });
    const w = await setup();
    try {
      await flushPromises();
      const cells = w.get('.payable-table').text();
      expect(cells).toContain('2.535 元');
      expect(cells).toContain('2.5001 元');
    } finally {
      w.unmount();
    }
  });

  it('历史套餐逐行显示零件和采购规格，只在计价行显示整套价格', async () => {
    const legacy = {
      ...line,
      legacy_package: true,
      status_display: '待归并',
      reference_unit_price: null,
      unit_price: '0.1400',
      amount: '501.15',
      package_summary: {
        name: '杯圈套餐',
        anchor_component_id: 'part-2',
        order_quantity: '901',
        reference_unit_price: '1.6100',
        reference_amount: '1450.61',
        components: [
          {
            id: 'part-1',
            name: '圆管管套',
            specification: '配圆管',
            color: '黑色',
            unit: '个',
            order_quantity: '3604.0000',
            received_quantity: '3604.0000',
            return_quantity: '0.0000',
            accepted_quantity: '3604.0000',
            missing_quantity: '0.0000',
            batches: [],
            purchase_material: {
              section_type_snapshot: 'PLASTIC',
              part_name_snapshot: '圆管管套',
              material_snapshot: 'PE',
              specification_snapshot: '',
              material_attributes_snapshot: { fields: [{ key: 'tube_size', label: '适配管材尺寸', value: 'Φ16' }] }
            }
          },
          {
            id: 'part-2',
            name: '杯圈',
            specification: '杯圈规格',
            color: '黑色',
            unit: '个',
            order_quantity: '901.0000',
            received_quantity: '901.0000',
            return_quantity: '0.0000',
            accepted_quantity: '901.0000',
            missing_quantity: '0.0000',
            batches: [],
            purchase_material: null
          }
        ],
        legacy_pricing: { state: 'NEEDS_REVIEW' as const, has_difference: false, can_close_short: false }
      }
    };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [legacy],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, can_price: false, can_sync_packages: true });
    const w = await setup();
    try {
      await flushPromises();
      const rows = w.findAll('.payable-table .el-table__body tr');
      expect(rows).toHaveLength(2);
      const headings = listHeadings(w);
      expect(headings).not.toContain('参考金额');
      const partCells = listCells(w);
      expect(partCells[headings.indexOf('订单数量')]?.text()).toBe('3604 个');
      expect(partCells[headings.indexOf('实收数量')]?.text()).toBe('3604 个');
      for (const value of ['圆管管套 + PE', '适配 Φ16 管', '3604 个', '已含套价']) {
        expect(rows[0]!.text()).toContain(value);
      }
      for (const value of ['杯圈', '杯圈规格', '901 套 × 1.61 元/套', '待核价', '待核对']) {
        expect(rows[1]!.text()).toContain(value);
      }
      expect(w.get('.payable-table').text()).not.toMatch(/0\.14|501\.15|1,450\.61/);
      expect(w.find('.payable-table .el-table__expand-icon').exists()).toBe(false);
      await openRows(w, 0);
      const preview = w.get('.pricing-table');
      expect(preview.findAll('tbody tr')).toHaveLength(2);
      expect(preview.findAll('td[rowspan="2"]')).toHaveLength(4);
      expect(preview.text()).toContain('1450.61 元（参考）');
      expect(button(w, '归并套餐')).toBeUndefined();
      expect(fetchPurchasePayable).not.toHaveBeenCalled();
      expect(updatePurchasePayablePricing).not.toHaveBeenCalled();
    } finally {
      w.unmount();
    }
  });

  it('旧套餐计入期初后不再给核价输入框', async () => {
    const legacy: PurchasePayableListLine = {
      ...line,
      legacy_package: true,
      covered_by_opening: true,
      package_summary: {
        name: '旧套餐',
        anchor_component_id: 'part-0',
        order_quantity: '10',
        reference_unit_price: '20',
        reference_amount: '200',
        components: [],
        legacy_pricing: { state: 'READY', has_difference: false, can_close_short: false }
      }
    };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [legacy],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, can_price: false, can_sync_packages: true });
    const w = await setup();
    try {
      await flushPromises();
      expect(w.get('.payable-table .status-tag').text()).toBe('计入期初');
      await openRows(w, 0);
      expect(w.find('input[aria-label$="核定单价"]').exists()).toBe(false);
      expect(w.get('.dialog-test .el-alert').text()).toContain('货款已计入期初余额');
    } finally {
      w.unmount();
    }
  });

  it('齐套的旧套餐带出采购套价，选择结算依据后转入同窗确认', async () => {
    const components = ['套件甲', '套件乙'].map((name, index) => ({
      id: `part-${index}`,
      name,
      specification: '',
      color: '',
      unit: '个',
      order_quantity: '10',
      received_quantity: '12',
      return_quantity: '0',
      accepted_quantity: '12',
      missing_quantity: '0',
      batches: [],
      purchase_material: null
    }));
    const legacy: PurchasePayableListLine = {
      ...line,
      legacy_package: true,
      package_summary: {
        name: '旧套餐',
        anchor_component_id: 'part-0',
        order_quantity: '10',
        reference_unit_price: '20',
        reference_amount: '200',
        components,
        legacy_pricing: { state: 'READY', has_difference: true, can_close_short: false }
      }
    };
    const canonical: PurchasePayable = {
      ...detail,
      id: 'grouped-payable',
      status: 'WAITING_FINANCE_CONFIRM',
      can_confirm: true,
      lines: [{ ...line, line_id: 'grouped-line', unit_price: '20', amount: '200.00', price_unit_text: '套' }]
    };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [legacy],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, can_price: false, can_sync_packages: true });
    vi.mocked(priceLegacyPurchasePackage).mockResolvedValue({ data: canonical, source_etag: '"v2"' });
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 1);
      const preview = w.get('.pricing-table');
      expect(preview.findAll('tbody tr')).toHaveLength(2);
      expect(preview.findAll('input[aria-label$="核定单价"]')).toHaveLength(1);
      expect(preview.get<HTMLInputElement>('input[aria-label="第1行核定单价"]').element.value).toBe('20');
      expect(priceLegacyPurchasePackage).not.toHaveBeenCalled();
      const basis = preview.findComponent({ name: 'ElSelect' });
      expect(basis.findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))).toEqual([
        '按订单 10 套',
        '按双方约定'
      ]);
      basis.vm.$emit('update:modelValue', 'ORDER');
      basis.vm.$emit('change', 'ORDER');
      await button(w, '核对完成').trigger('click');
      await flushPromises();
      expect(priceLegacyPurchasePackage).toHaveBeenCalledTimes(1);
      expect(priceLegacyPurchasePackage).toHaveBeenCalledWith(
        legacy.payable_id,
        {
          package_anchor_id: 'part-0',
          short_delivery_reference: undefined,
          lines: [
            {
              line_id: 'line-1',
              unit_price: '20',
              price_unit_text: '套',
              settlement_basis: 'ORDER',
              selection_quantity: '10'
            }
          ]
        },
        '"v1"'
      );
      expect(preview.text()).toContain('200.00 元');
      expect(button(w, '确认应付').attributes('disabled')).toBeUndefined();
    } finally {
      w.unmount();
    }
  });

  it('查询与回车不误清空条件，翻页沿用已应用条件，重置清空全部筛选', async () => {
    const w = await setup();
    try {
      await flushPromises();
      await w.get('input[aria-label="搜索采购应付"]').setValue('管材');
      const statuses = w.get('[aria-label="应付状态"]').findAll('button');
      expect(statuses.map(item => item.text())).toEqual([
        '待核对40',
        '待财务确认1',
        '待付款2',
        '部分已付',
        '已结清',
        '已作废1'
      ]);
      expect(statuses[0]!.attributes('aria-pressed')).toBe('true');
      await statuses[1]!.trigger('click');
      await flushPromises();
      expect(statuses[1]!.attributes('aria-pressed')).toBe('true');
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith(
        { status: 'WAITING_FINANCE_CONFIRM', page: 1, page_size: 50 },
        expect.any(AbortSignal)
      );
      await statuses[2]!.trigger('click');
      await flushPromises();
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith(
        { status: 'WAITING_PAYMENT', page: 1, page_size: 50 },
        expect.any(AbortSignal)
      );
      w.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'supplier-1');
      w.findComponent({ name: 'ElDatePicker' }).vm.$emit('update:modelValue', ['2026-11-01', '2026-11-30']);
      await w.get('form[role="search"]').trigger('submit');
      await flushPromises();
      const expected = {
        q: '管材',
        supplier_id: 'supplier-1',
        status: 'WAITING_PAYMENT',
        inbound_date_from: '2026-11-01',
        inbound_date_to: '2026-11-30',
        page: 1,
        page_size: 50
      };
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith(expected, expect.any(AbortSignal));
      await w.get('input[aria-label="搜索采购应付"]').setValue('尚未应用');
      const pagination = w.findComponent({ name: 'ElPagination' });
      pagination.vm.$emit('update:current-page', 2);
      pagination.vm.$emit('current-change', 2);
      await flushPromises();
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith({ ...expected, page: 2 }, expect.any(AbortSignal));
      await button(w, '重置').trigger('click');
      await flushPromises();
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith(
        { page: 1, page_size: 50, status: 'WAITING_PRICE' },
        expect.any(AbortSignal)
      );
    } finally {
      w.unmount();
    }
  });

  it('四个来源的筛选尾部都固定显示重置和查询，点查询后才生效', async () => {
    vi.mocked(listManualPayables).mockResolvedValue({ data: [], meta: { total: 0, page_size: 20 } });
    vi.mocked(listHistoricalPayables).mockResolvedValue({
      data: [],
      meta: { page: 1, page_size: 50, total: 0, party_count: 0, amount_total: '0.00' }
    });
    const w = await setup();
    const actions = () => w.findAll('[data-list-reset], [data-list-search]');
    try {
      await flushPromises();
      expect(actions().map(item => item.text())).toEqual(['重置', '查询']);
      expect(actions()[1]!.classes()).toContain('el-button--primary');
      expect(actions()[1]!.attributes('type')).toBe('submit');
      await w.get('input[aria-label="搜索采购应付"]').setValue('管材');
      expect(fetchPurchasePayableLines).toHaveBeenCalledOnce();
      await w.get('form[role="search"]').trigger('submit');
      await flushPromises();
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith(
        expect.objectContaining({ q: '管材' }),
        expect.any(AbortSignal)
      );
      await button(w, '手录记录').trigger('click');
      await flushPromises();
      expect(w.text()).toContain('暂无财务手录应付');
      await w.get('input[aria-label="查询手录应付"]').setValue('查不到');
      await w.get('form[role="search"]').trigger('submit');
      await flushPromises();
      expect(w.text()).toContain('没有匹配的手录应付');
      await button(w, '清除筛选').trigger('click');
      await flushPromises();
      expect((w.get('input[aria-label="查询手录应付"]').element as HTMLInputElement).value).toBe('');
      expect(w.text()).toContain('暂无财务手录应付');
      for (const source of ['期初与调账', '历史货款']) {
        await button(w, source).trigger('click');
        await flushPromises();
        expect(actions().map(item => item.text())).toEqual(['重置', '查询']);
      }
    } finally {
      w.unmount();
    }
  });

  it('材料分区下拉切换时回到第一页并保留已应用的搜索', async () => {
    const w = await setup();
    try {
      await flushPromises();
      await w.get('input[aria-label="搜索采购应付"]').setValue('HT-TEST-1');
      await w.get('form[role="search"]').trigger('submit');
      await flushPromises();
      const pagination = w.findComponent({ name: 'ElPagination' });
      pagination.vm.$emit('update:current-page', 2);
      pagination.vm.$emit('current-change', 2);
      await flushPromises();
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith(
        expect.objectContaining({ page: 2 }),
        expect.any(AbortSignal)
      );
      const selects = w.findAllComponents({ name: 'ElSelect' });
      const sectionSelect = selects[1]!;
      sectionSelect.vm.$emit('update:modelValue', 'PLASTIC');
      await flushPromises();
      expect(fetchPurchasePayableLines).toHaveBeenLastCalledWith(
        expect.objectContaining({ material_section: 'PLASTIC', q: 'HT-TEST-1', page: 1 }),
        expect.any(AbortSignal)
      );
      sectionSelect.vm.$emit('update:modelValue', '');
      await flushPromises();
      expect(vi.mocked(fetchPurchasePayableLines).mock.lastCall?.[0]).not.toHaveProperty('material_section');
    } finally {
      w.unmount();
    }
  });

  it('多选后全屏按供应商排列，只保存选中明细的价格和结算依据', async () => {
    const first = {
      ...line,
      part_name: '床边管',
      supplier_name: '乙供应商',
      amount: '125.00',
      unit_price: '2.00',
      tax_mode: '含税',
      freight_mode: '含运费'
    };
    const third = {
      ...line,
      line_id: 'line-3',
      payable_id: 'payable-2',
      part_name: '床头管',
      supplier_id: 'supplier-2',
      supplier_name: '甲供应商',
      quantity_review: {
        order_quantity: '100',
        expected_quantity: '100',
        received_quantity: '100',
        return_quantity: '5',
        accepted_quantity: '95',
        accepted_option: '95',
        previously_settled_quantity: '0',
        order_limit: '100',
        difference_quantity: '-5',
        selection_quantity: null,
        settlement_basis: '' as const,
        receipt_unit: 'KG',
        by_roots: false,
        multiple_batches: false,
        quantity_known: true,
        selection_required: true
      }
    };
    const second = { ...line, line_id: 'line-2', part_name: '上下短脚管' };
    const firstDetail = { ...detail, tax_mode: '含税', freight_mode: '含运费', lines: [first, second] };
    const thirdDetail = { ...detail, id: third.payable_id, number: 'CGYF002', etag: '"v2"', lines: [third] };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [first, second, third],
      meta: { page: 1, page_size: 20, total: 3, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockImplementation(async id =>
      id === first.payable_id ? firstDetail : thirdDetail
    );
    vi.mocked(updatePurchasePayablePricing).mockImplementation(async (id, input) => {
      const payable = id === first.payable_id ? firstDetail : thirdDetail;
      return {
        ...payable,
        lines: payable.lines.map(item => ({
          ...item,
          unit_price: input.lines.find(price => price.line_id === item.line_id)?.unit_price ?? item.unit_price
        }))
      };
    });
    vi.mocked(updatePurchasePayablePricing).mockRejectedValueOnce(new Error('连接中断'));
    const w = await setup();
    try {
      await flushPromises();
      const table = w.get('.payable-table');
      const firstDataCell = table.get('.el-table__body td:nth-child(2)');
      const checks = rowChecks(w);
      expect(openButton(w).attributes('disabled')).toBeDefined();
      await openButton(w).trigger('click');
      expect(w.find('.dialog-test').exists()).toBe(false);
      await firstDataCell.trigger('click');
      expect(checks[0]!.element.checked).toBe(true);
      await firstDataCell.trigger('click');
      expect(checks[0]!.element.checked).toBe(false);
      checks[0]!.element.closest('label')!.click();
      await flushPromises();
      expect(checks[0]!.element.checked).toBe(true);
      await checks[2]!.setValue(true);
      expect(openButton(w).text()).toBe('打开所选（2）');
      await openButton(w).trigger('click');
      await flushPromises();
      const preview = w.get('.dialog-test');
      expect(preview.attributes('data-fullscreen')).toBe('true');
      expect(preview.findAll('.el-table__body tr')).toHaveLength(2);
      expect(preview.findAll('.selection-supplier h3').map(heading => heading.text())).toEqual([
        '甲供应商',
        '乙供应商'
      ]);
      expect(preview.text()).toContain('125.00 元');
      expect(preview.text()).not.toContain('上下短脚管');
      const headings = preview.findAll('.el-table__header th').map(cell => cell.text());
      expect(headings).not.toContain('订单数量');
      expect(headings).toContain('采购参考单价');
      expect(headings).toContain('总价');
      expect(headings).toContain('结算依据');
      expect(headings.at(-1)).toBe('核定单价');
      const basis = preview.findComponent({ name: 'ElSelect' });
      basis.vm.$emit('update:modelValue', 'ACCEPTED');
      basis.vm.$emit('change', 'ACCEPTED');
      await preview.get('input[aria-label="第1行核定单价"]').setValue('3.251');
      await preview.get('input[aria-label="第2行核定单价"]').setValue('4');
      await button(w, '核对完成').trigger('click');
      await flushPromises();
      expect(updatePurchasePayablePricing).toHaveBeenCalledTimes(2);
      expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
        'payable-2',
        expect.objectContaining({
          lines: [
            expect.objectContaining({
              line_id: 'line-3',
              unit_price: '3.251',
              price_unit_text: 'KG',
              settlement_basis: 'ACCEPTED',
              selection_quantity: '95'
            })
          ]
        }),
        '"v2"'
      );
      expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
        'payable-1',
        expect.objectContaining({
          tax_mode: '含税',
          freight_mode: '含运费',
          lines: [
            expect.objectContaining({ line_id: 'line-1', unit_price: '4', tax_mode: '含税', freight_mode: '含运费' })
          ]
        }),
        '"v1"'
      );
      expect(preview.text()).toContain('CGYF002 保存失败：连接中断');
      expect((preview.get('input[aria-label="第1行核定单价"]').element as HTMLInputElement).value).toBe('3.251');
      await button(w, '核对完成').trigger('click');
      await flushPromises();
      expect(vi.mocked(updatePurchasePayablePricing).mock.calls.map(([id]) => id)).toEqual([
        'payable-2',
        'payable-1',
        'payable-2'
      ]);
      await w.get('.dialog-close').trigger('click');
      expect(w.find('.dialog-test').exists()).toBe(false);
      expect(openButton(w).attributes('disabled')).toBeDefined();
      expect(rowChecks(w).every(check => !check.element.checked)).toBe(true);
      await rowChecks(w)[1]!.setValue(true);
      expect(openButton(w).text()).toBe('打开所选（1）');
      await openButton(w).trigger('keydown', { key: 'Escape' });
      expect(openButton(w).attributes('disabled')).toBeDefined();
      expect(rowChecks(w).every(check => !check.element.checked)).toBe(true);
    } finally {
      w.unmount();
    }
  });

  it('弹窗区分采购参考单价、已核单价和本批总价', async () => {
    const billed = { ...line, line_id: 'billed', unit_price: '2.6000', amount: '247.00' };
    const quoted = {
      ...line,
      line_id: 'quoted',
      settlement_quantity: '2.4999',
      reference_unit_price: '0.4020',
      reference_amount: '200.00'
    };
    const unsettled = { ...line, line_id: 'unsettled', settlement_quantity: null, reference_amount: '200.00' };
    const lines = [billed, quoted, unsettled];
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: lines,
      meta: { page: 1, page_size: 20, total: 3, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, can_price: false, lines });
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0, 1, 2);
      const preview = w.get('.pricing-table');
      const headings = preview.findAll('th').map(cell => cell.text());
      const cells = preview.findAll('tbody tr').map(row => row.findAll('td'));
      const value = (row: number, heading: string) => cells[row]?.[headings.indexOf(heading)]?.text();
      expect(value(0, '核定单价')).toBe('2.60 元/KG');
      expect(value(0, '总价')).toBe('247.00 元');
      expect(value(0, '退货数量')).toBe('5 KG');
      expect(value(0, '合格数量')).toBe('95 KG');
      expect(value(1, '采购参考单价')).toBe('0.402 元/KG');
      expect(value(1, '总价')).toBe('1.00 元（参考）');
      expect(value(2, '总价')).toBe('待定结算数量');
      expect(preview.text()).not.toContain('200.00');
    } finally {
      w.unmount();
    }
  });

  it.each([
    {
      savedPrice: null,
      savedAmount: null,
      visibleAmount: '200.00 元（参考）',
      defaultPrice: '20',
      changedPrice: undefined
    },
    { savedPrice: '12', savedAmount: '120.00', visibleAmount: '120.00 元', defaultPrice: '12', changedPrice: '13' }
  ])(
    '勾选一个部件打开整套，只保存一条套价（默认 $defaultPrice）',
    async ({ savedPrice, savedAmount, visibleAmount, defaultPrice, changedPrice }) => {
      const components = ['计价部件', '套件甲', '套件乙'].map((name, index) => ({
        id: `part-${index}`,
        name,
        specification: '',
        color: '',
        unit: '个',
        order_quantity: '10',
        received_quantity: '10',
        return_quantity: '0',
        accepted_quantity: '10',
        missing_quantity: '0',
        batches: [],
        purchase_material: null
      }));
      const setLine: PurchasePayableListLine = {
        ...line,
        source_unit_text_snapshot: '套',
        price_unit_text: '套',
        settlement_quantity: '10',
        unit_price: savedPrice,
        amount: savedAmount,
        package_summary: {
          name: '测试套餐',
          anchor_component_id: 'part-0',
          order_quantity: '10',
          reference_unit_price: '20.0000',
          reference_amount: '200',
          components: [components[1]!],
          full_components: components
        },
        package: {
          state: 'READY',
          order_quantity: '10',
          reference_unit_price: '20',
          completed_receipt_date: '2026-11-01',
          settlement_month: '2026-11',
          can_close_short: false,
          full_order_received: true,
          short_delivery_reference: '',
          purchase_completion: null,
          historical_payable: false,
          components
        }
      };
      vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
        data: [setLine],
        meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
      });
      vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, lines: [setLine] });
      const submittedPrice = changedPrice ?? defaultPrice;
      vi.mocked(updatePurchasePayablePricing).mockResolvedValue({
        ...detail,
        lines: [{ ...setLine, unit_price: submittedPrice }]
      });
      const w = await setup();
      try {
        await flushPromises();
        expect(w.findAll('.payable-table .el-table__body tr')).toHaveLength(1);
        await openRows(w, 0);
        const preview = w.get('.dialog-test');
        expect(preview.findAll('.el-table__body tr')).toHaveLength(3);
        expect(preview.text()).toContain('套件甲');
        expect(preview.text()).toContain('套件乙');
        expect(preview.text()).toContain('计价部件');
        expect(preview.findAll('td[rowspan="3"]')).toHaveLength(4);
        expect(preview.text()).toContain('20.00 元/套');
        expect(preview.text()).toContain('10 个');
        expect(preview.text()).toContain(visibleAmount);
        expect(preview.findAll('input[aria-label$="核定单价"]')).toHaveLength(1);
        const input = preview.get<HTMLInputElement>('input[aria-label="第1行核定单价"]');
        expect(input.element.value).toBe(defaultPrice);
        if (changedPrice !== undefined) await input.setValue(changedPrice);
        await button(w, '核对完成').trigger('click');
        await flushPromises();
        expect(updatePurchasePayablePricing).toHaveBeenCalledTimes(1);
        expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
          line.payable_id,
          expect.objectContaining({
            lines: [
              expect.objectContaining({ line_id: setLine.line_id, unit_price: submittedPrice, price_unit_text: '套' })
            ]
          }),
          '"v1"'
        );
      } finally {
        w.unmount();
      }
    }
  );

  it('按根入库的管材在多选弹窗保留收退根数和公斤计价', async () => {
    const rootLine: PurchasePayableListLine = {
      ...line,
      received_quantity: '30',
      return_quantity: '6',
      receipt_bar_counts: { received: 5, returned: 1 },
      received_weight_kg: null,
      return_weight_kg: null,
      accepted_weight_kg: null,
      settlement_quantity: '9.6000',
      quantity_review: {
        order_quantity: '4',
        expected_quantity: '4',
        received_quantity: '5',
        return_quantity: '1',
        accepted_quantity: '4',
        accepted_option: '4',
        previously_settled_quantity: '0',
        order_limit: '4',
        difference_quantity: '0',
        selection_quantity: '4',
        settlement_basis: 'MATCHED',
        receipt_unit: '根',
        by_roots: true,
        multiple_batches: false,
        quantity_known: true,
        selection_required: false
      }
    };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [rootLine],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, lines: [rootLine] });
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0);
      const preview = w.get('.pricing-table');
      for (const value of ['5 根', '1 根', '2.50 元/KG', '24.00 元（参考）']) expect(preview.text()).toContain(value);
    } finally {
      w.unmount();
    }
  });

  it('切账日及以前收货的应付标为计入期初，不再核价和确认', async () => {
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [{ ...line, covered_by_opening: true }],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, can_price: false });
    const w = await setup();
    try {
      await flushPromises();
      expect(w.get('.payable-table .status-tag').text()).toBe('计入期初');
      await openRows(w, 0);
      expect(w.get('.dialog-test .el-alert').text()).toContain('货款已计入期初余额');
      expect(w.find('input[aria-label="第1行核定单价"]').exists()).toBe(false);
      expect(button(w, '核对完成')).toBeUndefined();
      expect(button(w, '确认应付')).toBeUndefined();
    } finally {
      w.unmount();
    }
  });

  it('待质检时能核价，财务确认按接口办理条件显示', async () => {
    const lines = [line, { ...line, line_id: 'fully-returned', settlement_quantity: '0.0000' }];
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: lines,
      meta: { page: 1, page_size: 20, total: 2, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({
      ...detail,
      status: 'WAITING_FINANCE_CONFIRM',
      can_confirm: false,
      blocked_reason: '本批入库仍待质检，可先核价，品质确认后再确认应付。',
      lines
    });
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0, 1);
      expect(w.find('.pricing-table [title*="本批入库仍待质检"]').exists()).toBe(true);
      expect(button(w, '确认应付').attributes('disabled')).toBeDefined();
      await w.get('input[aria-label="第1行核定单价"]').setValue('2');
      expect(w.find('input[aria-label="第2行核定单价"]').exists()).toBe(false);
      await button(w, '保存修改').trigger('click');
      await flushPromises();
      expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
        'payable-1',
        expect.objectContaining({
          lines: [expect.objectContaining({ line_id: 'line-1', unit_price: '2' })]
        }),
        '"v1"'
      );
    } finally {
      w.unmount();
    }
  });

  it.each([
    { action: '直接完成', enteredPrice: undefined, submittedPrice: '2.5' },
    { action: '留空', enteredPrice: '', submittedPrice: '2.5' },
    { action: '改价', enteredPrice: '3.25', submittedPrice: '3.25' }
  ])('采购单价默认带入，$action 时提交核对价并沿用 ETag', async ({ enteredPrice, submittedPrice }) => {
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0);
      expect(fetchPurchasePayable).toHaveBeenCalledWith('payable-1', expect.any(AbortSignal));
      const price = w.get<HTMLInputElement>('input[aria-label="第1行核定单价"]');
      expect(price.element.value).toBe('2.5');
      expect(w.find('.dialog-test').text()).toContain('2.50 元');
      expect(updatePurchasePayablePricing).not.toHaveBeenCalled();
      if (enteredPrice !== undefined) await price.setValue(enteredPrice);
      await button(w, '核对完成').trigger('click');
      await flushPromises();
      expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
        'payable-1',
        expect.objectContaining({
          lines: [expect.objectContaining({ line_id: 'line-1', unit_price: submittedPrice, price_unit_text: 'KG' })]
        }),
        '"v1"'
      );
    } finally {
      w.unmount();
    }
  });

  it.each([null, '0.0000'])('没有可用采购单价（%s）时留空，待手填后核对', async referencePrice => {
    const unpricedLine = { ...line, reference_unit_price: referencePrice };
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, lines: [unpricedLine] });
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0);
      const price = w.get<HTMLInputElement>('input[aria-label="第1行核定单价"]');
      expect(price.element.value).toBe('');
      expect(button(w, '核对完成').attributes('disabled')).toBeDefined();
      await price.setValue('3');
      await button(w, '核对完成').trigger('click');
      await flushPromises();
      expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
        'payable-1',
        expect.objectContaining({
          lines: [expect.objectContaining({ line_id: 'line-1', unit_price: '3' })]
        }),
        '"v1"'
      );
    } finally {
      w.unmount();
    }
  });

  it('差异行保存约定数量及依据，确认前保留单价与数量的待保存状态', async () => {
    vi.mocked(fetchPurchasePayable).mockResolvedValue({
      ...detail,
      status: 'WAITING_FINANCE_CONFIRM',
      can_confirm: true,
      tax_mode: '含税',
      freight_mode: '含运费',
      lines: [
        {
          ...line,
          source_unit_text_snapshot: '根',
          settlement_quantity: '1100',
          unit_price: '2.0000',
          quantity_review: {
            order_quantity: '1100',
            expected_quantity: '1100',
            received_quantity: '1120',
            return_quantity: '0',
            accepted_quantity: '1120',
            accepted_option: '1120',
            previously_settled_quantity: '0',
            order_limit: '1100',
            difference_quantity: '20',
            selection_quantity: '1100',
            settlement_basis: 'ORDER',
            receipt_unit: '根',
            by_roots: false,
            multiple_batches: false,
            quantity_known: true,
            selection_required: true
          }
        }
      ]
    });
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0);
      const choice = w.find('.pricing-table').findComponent({ name: 'ElSelect' });
      expect(choice.findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))).toEqual([
        '按订单 1100 根',
        '按合格实收 1120 根',
        '按双方约定'
      ]);
      choice.vm.$emit('update:modelValue', 'AGREED');
      choice.vm.$emit('change', 'AGREED');
      await flushPromises();
      await w.get('input[aria-label="第1行本次结算数量"]').setValue('1110');
      expect(button(w, '确认应付').attributes('disabled')).toBeDefined();
      await button(w, '保存修改').trigger('click');
      await flushPromises();
      expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
        'payable-1',
        expect.objectContaining({
          lines: [expect.objectContaining({ settlement_basis: 'AGREED', selection_quantity: '1110', unit_price: '2' })]
        }),
        '"v1"'
      );
    } finally {
      w.unmount();
    }
  });

  it('保留从来源单通过 payable_id 打开详情的入口', async () => {
    state.query = '?payable_id=payable-1';
    const w = await setup();
    try {
      await flushPromises();
      expect(fetchPurchasePayableLines).toHaveBeenCalledWith(
        { payable_id: 'payable-1', page: 1, page_size: 100 },
        expect.any(AbortSignal)
      );
      expect(w.get('.pricing-table').text()).toContain('测试管材');
      expect(fetchPurchasePayable).toHaveBeenCalledWith('payable-1', expect.any(AbortSignal));
      await w.get('.dialog-close').trigger('click');
      await flushPromises();
      expect(router.currentRoute.value.fullPath).toBe('/list');
    } finally {
      w.unmount();
    }
  });

  it('套餐差异按套数选择，少交的终交依据修改后须先保存', async () => {
    const packageLine = {
      ...line,
      source_unit_text_snapshot: '套',
      part_name: '测试套餐',
      package: {
        state: 'READY',
        order_quantity: '1100',
        reference_unit_price: '1',
        completed_receipt_date: '2026-11-05',
        settlement_month: '2026-11',
        full_order_received: true,
        can_close_short: false,
        short_delivery_reference: '',
        purchase_completion: null,
        historical_payable: false,
        components: [
          {
            id: 'component-1',
            name: '套餐部件',
            specification: '20×1',
            color: '黑色',
            unit: '件',
            order_quantity: '2200',
            received_quantity: '2220',
            return_quantity: '0',
            accepted_quantity: '2220',
            missing_quantity: '0',
            batches: [
              {
                inbound_id: 'source-1',
                inbound_number: 'RK002',
                inbound_date: '2026-11-05',
                received_quantity: '2220',
                return_quantity: '0',
                accepted_quantity: '2220',
                unit: '件'
              }
            ]
          }
        ]
      },
      quantity_review: {
        order_quantity: '1100',
        expected_quantity: '1100',
        received_quantity: null,
        return_quantity: null,
        accepted_quantity: '1100',
        accepted_option: '1100',
        previously_settled_quantity: null,
        order_limit: '1100',
        difference_quantity: null,
        selection_quantity: null,
        settlement_basis: '',
        receipt_unit: '套',
        by_roots: false,
        multiple_batches: false,
        quantity_known: true,
        selection_required: true
      }
    } satisfies PurchasePayableListLine;
    const displayLine = {
      ...packageLine,
      package_summary: {
        name: '测试套餐',
        anchor_component_id: 'component-1',
        order_quantity: '1100',
        reference_unit_price: '1',
        reference_amount: '1100.00',
        components: packageLine.package.components.map(component => ({ ...component, purchase_material: null }))
      }
    };
    vi.mocked(fetchPurchasePayableLines).mockResolvedValue({
      data: [displayLine],
      meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
    });
    vi.mocked(fetchPurchasePayable).mockResolvedValue({ ...detail, lines: [packageLine] });
    const w = await setup();
    try {
      await flushPromises();
      await openRows(w, 0);
      const pricing = w.get('.pricing-table');
      const options = pricing.findComponent({ name: 'ElSelect' }).findAllComponents({ name: 'ElOption' });
      expect(options.map(option => option.props('label'))).toEqual(['按订单 1100 套', '按双方约定']);
      for (const value of ['套餐部件', '2220 件', '2026-11-05']) expect(pricing.text()).toContain(value);

      vi.mocked(fetchPurchasePayable).mockResolvedValue({
        ...detail,
        can_confirm: true,
        status: 'WAITING_FINANCE_CONFIRM',
        tax_mode: '含税',
        freight_mode: '含运费',
        lines: [
          {
            ...packageLine,
            unit_price: '1',
            amount: '1000.00',
            package: {
              ...packageLine.package,
              full_order_received: false,
              can_close_short: true,
              short_delivery_reference: '供应商交货确认单'
            },
            quantity_review: {
              ...packageLine.quantity_review,
              order_limit: null,
              settlement_basis: 'AGREED',
              selection_quantity: '1000'
            }
          }
        ]
      });
      await w.get('.dialog-close').trigger('click');
      await openRows(w, 0);
      expect(button(w, '确认应付').attributes('disabled')).toBeUndefined();
      await w.get('input[aria-label="第1行供应商终交依据"]').setValue('新交货确认单');
      expect(button(w, '确认应付').attributes('disabled')).toBeDefined();
      await button(w, '保存修改').trigger('click');
      await flushPromises();
      expect(updatePurchasePayablePricing).toHaveBeenCalledWith(
        'payable-1',
        expect.objectContaining({
          short_delivery_reference: '新交货确认单'
        }),
        '"v1"'
      );
    } finally {
      w.unmount();
    }
  });

  it('加载失败不伪装成零条或空列表，无权限不发业务请求', async () => {
    vi.mocked(fetchPurchasePayableLines).mockRejectedValueOnce(new Error('加载失败测试'));
    const w = await setup();
    try {
      await flushPromises();
      expect(w.text()).toContain('加载失败测试');
      expect(w.text()).not.toContain('暂无采购应付明细');
      expect(w.text()).not.toContain('0 条计价明细');
    } finally {
      w.unmount();
    }
    vi.clearAllMocks();
    state.allowed = false;
    const denied = await setup();
    try {
      await flushPromises();
      expect(denied.text()).toContain('没有采购应付查看权限');
      expect(fetchPurchasePayableLines).not.toHaveBeenCalled();
      expect(fetchPurchasePayableFilterOptions).not.toHaveBeenCalled();
    } finally {
      denied.unmount();
    }
  });
});
