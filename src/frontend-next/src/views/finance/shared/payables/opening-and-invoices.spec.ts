import { flushPromises } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { beforeEach, expect, it, vi } from 'vitest';
import {
  listOpeningPayables,
  listPayableAdjustments,
  voidOpeningPayable,
  voidPayableAdjustment
} from '@/api/financeOpeningAdjustments';
import { createSupplierInvoice, listSupplierInvoices, voidSupplierInvoice } from '@/api/financeSupplierInvoices';
import { manualOptions } from '@/api/financeManualPayables';
import { payableRoute } from '../../supplierLedgerDisplay';
import { findButton as button, mountFinance } from '../spec-support';
import SupplierInvoiceDialog from './invoice-dialog.vue';
import OpeningPanel from './opening-panel.vue';

const state = vi.hoisted(() => ({ permissions: [] as string[] }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: null,
    hasPermission: (permission: string) => state.permissions.includes(permission)
  })
}));
vi.mock('@/api/financeOpeningAdjustments', () => ({
  listOpeningPayables: vi.fn(),
  listPayableAdjustments: vi.fn(),
  voidOpeningPayable: vi.fn(),
  voidPayableAdjustment: vi.fn()
}));
vi.mock('@/api/financeSupplierInvoices', () => ({
  createSupplierInvoice: vi.fn(),
  listSupplierInvoices: vi.fn(),
  voidSupplierInvoice: vi.fn()
}));
vi.mock('@/api/financeManualPayables', () => ({ manualOptions: vi.fn() }));

const meta = { total: 1, page: 1, page_size: 20 };
const row = {
  id: 'row-1',
  number: 'QCYF1',
  party_name: '测试单位',
  amount: '1000.00',
  paid_amount: '0.00',
  remaining_amount: '1000.00',
  payment_status: 'WAITING_PAYMENT',
  status: 'ACTIVE',
  status_display: '有效',
  etag: '"v1"'
};

beforeEach(() => {
  vi.clearAllMocks();
  state.permissions = ['finance.confirm_purchasepayable'];
  vi.mocked(listOpeningPayables).mockResolvedValue({ data: [row], meta } as never);
  vi.mocked(listPayableAdjustments).mockResolvedValue({ data: [{ ...row, number: 'YFTZ1' }], meta } as never);
  vi.mocked(listSupplierInvoices).mockResolvedValue({
    data: [{ ...row, number: 'GYFP1', amount: '88.00' }],
    meta
  } as never);
  vi.mocked(manualOptions).mockResolvedValue({
    suppliers: [{ id: 'supplier-1', name: '甲材料' }],
    factories: []
  } as never);
  vi.spyOn(ElMessageBox, 'prompt').mockResolvedValue({ value: ' 录错 ', action: 'confirm' } as never);
});

it('重新打开时沿用搜索条件，期初与调账可凭版本作废', async () => {
  const { wrapper } = await mountFinance(OpeningPanel, {
    props: { partyType: 'SUPPLIER', query: '测试', subTab: 'opening' }
  });
  expect(listOpeningPayables).toHaveBeenCalledWith(
    { page: 1, q: '测试', party_type: 'SUPPLIER' },
    expect.any(AbortSignal)
  );
  await button(wrapper, '作废')!.trigger('click');
  await flushPromises();
  expect(voidOpeningPayable).toHaveBeenCalledWith('row-1', '录错', '"v1"');
  await wrapper.setProps({ subTab: 'adjustment' });
  await flushPromises();
  await button(wrapper, '作废')!.trigger('click');
  await flushPromises();
  expect(voidPayableAdjustment).toHaveBeenCalledWith('row-1', '录错', '"v1"');
  wrapper.unmount();
});

it('搜索无结果与本来没有记录分开提示', async () => {
  const empty = { data: [], meta: { ...meta, total: 0 } } as never;
  vi.mocked(listOpeningPayables).mockResolvedValue(empty);
  vi.mocked(listPayableAdjustments).mockResolvedValue(empty);
  const { wrapper } = await mountFinance(OpeningPanel, {
    props: { partyType: 'SUPPLIER', query: '查不到', subTab: 'opening' }
  });
  expect(wrapper.text()).toContain('没有匹配的期初记录');
  await button(wrapper, '清除筛选')!.trigger('click');
  expect(wrapper.emitted('clearSearch')).toHaveLength(1);
  await wrapper.setProps({ query: '', subTab: 'adjustment' });
  await flushPromises();
  expect(wrapper.text()).toContain('暂无调账 / 扣款记录');
  wrapper.unmount();
});

it('没有确认权限时不显示作废', async () => {
  state.permissions = [];
  const { wrapper } = await mountFinance(OpeningPanel, {
    props: { partyType: 'FACTORY', query: '', subTab: 'opening' }
  });
  expect(button(wrapper, '作废')).toBeUndefined();
  wrapper.unmount();
});

it('收票登记选定单位后列出已登记发票，可作废', async () => {
  const { wrapper } = await mountFinance(SupplierInvoiceDialog, { props: { modelValue: true } });
  expect(listSupplierInvoices).not.toHaveBeenCalled();
  wrapper.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'supplier-1');
  await flushPromises();
  expect(listSupplierInvoices).toHaveBeenCalledWith({ page: 1, supplier_id: 'supplier-1' }, expect.any(AbortSignal));
  expect(wrapper.text()).toContain('88.00');
  await button(wrapper, '作废')!.trigger('click');
  await flushPromises();
  expect(voidSupplierInvoice).toHaveBeenCalledWith('row-1', '录错', '"v1"');
  expect(listSupplierInvoices).toHaveBeenCalledTimes(2);
  expect(createSupplierInvoice).not.toHaveBeenCalled();
  wrapper.unmount();
});

it('加工厂的期初单从外发应付打开', () => {
  expect(payableRoute('OPENING', 'x', true).name).toBe('finance-outsource-payables');
  expect(payableRoute('OPENING', 'x').name).toBe('finance-purchase-payables');
});

it('收票金额按文字换算成两位小数，小于等于 0 不提交', async () => {
  vi.mocked(createSupplierInvoice).mockResolvedValue({} as never);
  const { wrapper } = await mountFinance(SupplierInvoiceDialog, { props: { modelValue: true } });
  wrapper.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'supplier-1');
  await flushPromises();
  const amount = wrapper.get('input[aria-label="金额（元）"]');
  for (const value of ['', '0', '-5', '0.004', '十元']) {
    await amount.setValue(value);
    await button(wrapper, '确认登记')!.trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('请输入大于 0 的发票金额。');
  }
  expect(createSupplierInvoice).not.toHaveBeenCalled();
  await amount.setValue('1.005');
  await button(wrapper, '确认登记')!.trigger('click');
  await flushPromises();
  expect(createSupplierInvoice).toHaveBeenCalledWith(
    expect.objectContaining({ supplier_id: 'supplier-1', factory_id: null, amount: '1.01', tax_rate: null })
  );
  wrapper.unmount();
});
