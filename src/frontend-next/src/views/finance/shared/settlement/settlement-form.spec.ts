import type { Component } from 'vue';
import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { AxiosError } from 'axios';
import type { AxiosResponse } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createSupplierSettlement,
  fetchEligibleSupplierPayables,
  fetchEligibleSupplierPayments
} from '@/api/financeSupplierLedger';
import { fetchStandalonePaymentOptions, registerStandalonePayment } from '@/api/financeSupplierPayments';
import { findButton, mountFinance } from '../spec-support';
import SettlementForm from './settlement-form.vue';

vi.mock('@/api/financeSupplierLedger', async importOriginal => ({
  ...(await importOriginal<typeof import('@/api/financeSupplierLedger')>()),
  createSupplierSettlement: vi.fn(),
  fetchEligibleSupplierPayables: vi.fn(),
  fetchEligibleSupplierPayments: vi.fn()
}));
vi.mock('@/api/financeSupplierPayments', async importOriginal => ({
  ...(await importOriginal<typeof import('@/api/financeSupplierPayments')>()),
  fetchStandalonePaymentOptions: vi.fn(),
  registerStandalonePayment: vi.fn()
}));

const application = {
  id: 'application-1',
  number: 'FKSQ-TEST-1',
  party_type: 'SUPPLIER',
  supplier_id: 'supplier-1',
  factory_id: null,
  supplier_name: '测试材料商',
  payee: '测试材料商',
  remaining_amount: '100.00'
};
const previousPayment = {
  id: 'payment-old',
  number: 'FK-TEST-0',
  party_type: 'SUPPLIER',
  supplier_id: 'supplier-1',
  factory_id: null,
  account_id: 'account-1',
  nature: 'GOODS',
  business_date: '2026-12-01',
  payee: '测试材料商',
  amount: '80.00',
  voucher: 'TEST-VOUCHER'
};
const eligiblePayment = {
  id: 'payment-1',
  number: 'FK-TEST-1',
  party_type: 'SUPPLIER',
  supplier_id: 'supplier-1',
  factory_id: null,
  supplier_name: '测试材料商',
  nature_display: '货款',
  business_date: '2026-12-05',
  available_amount: '100.00',
  etag: '"p1"'
};
const payable = (id: string, available: string) => ({
  id,
  number: `YF-${id}`,
  payable_kind: 'PURCHASE',
  inbound_date: '2026-12-01',
  confirmed_date: '2026-12-08',
  amount: available,
  available_amount: available
});
const previousOffset = (amounts: Record<string, string>, day = '2026-12-10') => ({
  id: 'offset-old',
  number: 'DZ-TEST-0',
  business_date: day,
  payment_id: 'payment-1',
  allocations: Object.entries(amounts).map(([id, amount]) => ({
    payable_id: id,
    payable_number: `YF-${id}`,
    payable_kind: 'PURCHASE',
    amount
  }))
});

const failure = (status: number, code = 'CONFLICT') =>
  new AxiosError('x', undefined, undefined, undefined, {
    status,
    data: { error: { code, message: '单据已变化' } }
  } as AxiosResponse);
const open = async (props: Record<string, unknown>) =>
  (await mountFinance(SettlementForm as Component, { props })).wrapper;
async function submit(wrapper: VueWrapper) {
  await wrapper.get('form').trigger('submit');
  await flushPromises();
}
const fill = (wrapper: VueWrapper, label: string, value: string) =>
  wrapper.get(`input[aria-label="${label}"]`).setValue(value);

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchStandalonePaymentOptions).mockResolvedValue({
    suppliers: [{ id: 'supplier-1', party_type: 'SUPPLIER', supplier_name: '测试材料商' }],
    accounts: [{ id: 'account-1', name: '测试账户', code: 'T01', etag: '"a1"' }]
  } as never);
  vi.mocked(registerStandalonePayment).mockResolvedValue({ number: 'FK-TEST-2' } as never);
  vi.mocked(createSupplierSettlement).mockResolvedValue({ number: 'DZ-TEST-1' } as never);
  vi.mocked(fetchEligibleSupplierPayments).mockResolvedValue([eligiblePayment] as never);
  vi.mocked(fetchEligibleSupplierPayables).mockResolvedValue([payable('a', '60.00'), payable('b', '70.00')] as never);
});

describe('登记付款', () => {
  const props = { standalone: true, application, draft: { kind: 'payments', previous: previousPayment } };

  it('金额不合规或超过申请剩余时不提交', async () => {
    const wrapper = await open(props);
    try {
      await fill(wrapper, '实付金额', '0.001');
      await submit(wrapper);
      expect(wrapper.text()).toContain('实付金额须大于 0，最多两位小数。');
      await fill(wrapper, '实付金额', '100.01');
      await submit(wrapper);
      expect(wrapper.text()).toContain('实付金额不能超过申请剩余金额。');
      expect(registerStandalonePayment).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
    }
  });

  it('结果不明时锁住窗口，用原内容和原键重试，成功后才关闭', async () => {
    vi.mocked(registerStandalonePayment).mockRejectedValueOnce(failure(502));
    const wrapper = await open(props);
    try {
      await submit(wrapper);
      expect(wrapper.text()).toContain('暂时无法确认提交结果，请使用原单据重试。');
      expect(findButton(wrapper, '取消')!.attributes('disabled')).toBeDefined();
      expect(findButton(wrapper, '重试原提交')).toBeDefined();
      expect(wrapper.emitted('saved')).toBeUndefined();
      await submit(wrapper);
      const [first, second] = vi.mocked(registerStandalonePayment).mock.calls;
      expect(second).toEqual(first);
      expect(first[0]).toMatchObject({
        supplier_id: 'supplier-1',
        account_id: 'account-1',
        amount: '80.00',
        application_id: 'application-1',
        auto_offset: true,
        replaces_id: 'payment-old'
      });
      expect(first[1]).toBe('"a1"');
      expect(wrapper.emitted('saved')).toHaveLength(1);
    } finally {
      wrapper.unmount();
    }
  });

  it('版本冲突要先刷新选项；超出单位净额只需改小金额，并换新键提交', async () => {
    vi.mocked(registerStandalonePayment)
      .mockRejectedValueOnce(failure(409, 'PARTY_NET_AMOUNT_EXCEEDED'))
      .mockRejectedValueOnce(failure(412));
    const wrapper = await open(props);
    try {
      await submit(wrapper);
      expect(findButton(wrapper, '刷新选项')).toBeUndefined();
      await fill(wrapper, '实付金额', '50.00');
      await submit(wrapper);
      const [first, second] = vi.mocked(registerStandalonePayment).mock.calls;
      expect(second[0].amount).toBe('50.00');
      expect(second[2]).not.toBe(first[2]);
      await submit(wrapper);
      expect(registerStandalonePayment).toHaveBeenCalledTimes(2);
      await findButton(wrapper, '刷新选项')!.trigger('click');
      await flushPromises();
      expect(fetchStandalonePaymentOptions).toHaveBeenCalledTimes(2);
      await submit(wrapper);
      expect(registerStandalonePayment).toHaveBeenCalledTimes(3);
    } finally {
      wrapper.unmount();
    }
  });
});

describe('抵账', () => {
  it('带入原抵账金额，提交付款单版本和各张应付的金额', async () => {
    const wrapper = await open({ draft: { kind: 'offsets', previous: previousOffset({ a: '30.10', gone: '9.00' }) } });
    try {
      await fill(wrapper, 'YF-b 本次抵账金额', '0.20');
      expect(wrapper.text()).toContain('30.30');
      await submit(wrapper);
      expect(createSupplierSettlement).toHaveBeenCalledWith(
        'offsets',
        {
          payment_id: 'payment-1',
          offset_on: '2026-12-10',
          allocations: [
            { payable_id: 'a', amount: '30.10' },
            { payable_id: 'b', amount: '0.20' }
          ],
          replaces_id: 'offset-old'
        },
        '"p1"',
        expect.any(String)
      );
    } finally {
      wrapper.unmount();
    }
  });

  it.each([
    [{ a: '0' }, '2026-12-10', '至少填写一笔大于 0 的抵账金额，最多两位小数。'],
    [{ a: '60.01' }, '2026-12-10', '抵账金额超出付款可用额或应付未抵额。'],
    [{ a: '50.00', b: '50.01' }, '2026-12-10', '抵账金额超出付款可用额或应付未抵额。'],
    [{ a: '10.00' }, '2026-12-07', '抵账日期不得早于付款日期或应付确认日期。']
  ])('分配 %o、日期 %s 时不提交', async (amounts, day, message) => {
    const wrapper = await open({
      draft: { kind: 'offsets', previous: previousOffset(amounts as Record<string, string>, day) }
    });
    try {
      await submit(wrapper);
      expect(wrapper.text()).toContain(message);
      expect(createSupplierSettlement).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
    }
  });
});
