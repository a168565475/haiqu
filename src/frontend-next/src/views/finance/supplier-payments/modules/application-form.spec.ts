import type { Component } from 'vue';
import { flushPromises } from '@vue/test-utils';
import { AxiosError, type AxiosResponse } from 'axios';
import { expect, it, vi } from 'vitest';
import { apiClient } from '@/api/request';
import type { SupplierLedgerOption } from '@/types/financeSupplierLedger';
import { mountFinance } from '../../shared/spec-support';
import SupplierPaymentApplicationForm from './application-form.vue';

it('加工厂申请按本厂的外发应付和归属月选款，提交真实外发单据编号', async () => {
  const factory: SupplierLedgerOption = {
    id: 'same-id',
    party_type: 'FACTORY',
    supplier_name: '同名工厂',
    supplier_number: 'W001'
  };
  const get = vi.spyOn(apiClient, 'get').mockResolvedValue({
    data: {
      data: [
        {
          month: '2026-12',
          current_balance: '192.00',
          occupied_amount: '0.00',
          requestable_amount: '192.00',
          payables: [
            {
              id: 'outsource-1',
              number: 'WFYF1',
              payable_kind: 'OUTSOURCE',
              inbound_date: '2026-12-01',
              confirmed_amount: '192.00',
              current_balance: '192.00',
              offset_amount: '0.00',
              occupied_amount: '0.00',
              requestable_amount: '192.00',
              payment_term_months: 1,
              due_month: '2027-01'
            }
          ]
        }
      ]
    }
  });
  const post = vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { data: { id: 'app-1', number: 'FKSQ1' } } });
  const { wrapper } = await mountFinance(SupplierPaymentApplicationForm as Component, {
    props: {
      initialSupplier: 'factory:same-id',
      suppliers: [{ ...factory, party_type: 'SUPPLIER', supplier_name: '材料商' }, factory],
      loadingSuppliers: false
    }
  });
  try {
    expect(get).toHaveBeenCalledWith('/api/v1/finance/supplier-payment-applications/eligible-payables/', {
      params: { factory_id: factory.id, due_through_month: undefined },
      signal: expect.any(AbortSignal)
    });
    await wrapper.get('.month-toggle').trigger('click');
    expect(wrapper.get('table[aria-label="2026-12 外发应付明细"]').text()).toContain('WFYF1');
    await wrapper.get('.month-row input[type="checkbox"]').setValue(true);
    await wrapper.get('[id="supplier-payment-application"]').trigger('submit');
    await flushPromises();
    expect(post).toHaveBeenCalledWith(
      '/api/v1/finance/supplier-payment-applications/',
      {
        factory_id: factory.id,
        applied_on: expect.any(String),
        payee: '同名工厂',
        note: '',
        lines: [{ payable_id: 'outsource-1', amount: '192.00' }]
      },
      { headers: { 'Idempotency-Key': expect.any(String) } }
    );
  } finally {
    wrapper.unmount();
    get.mockRestore();
    post.mockRestore();
  }
});

it('申请超出单位净额时可直接改小金额再提交，不必刷新重选', async () => {
  const supplier: SupplierLedgerOption = { id: 'supplier-1', supplier_name: '华东管材', supplier_number: 'GYS01' };
  const get = vi.spyOn(apiClient, 'get').mockResolvedValue({
    data: {
      data: [
        {
          month: '2026-12',
          current_balance: '100.00',
          occupied_amount: '0.00',
          requestable_amount: '100.00',
          payables: [
            {
              id: 'manual-1',
              number: 'CGYF1',
              payable_kind: 'MANUAL',
              inbound_date: '2026-12-01',
              confirmed_amount: '100.00',
              current_balance: '100.00',
              offset_amount: '0.00',
              occupied_amount: '0.00',
              requestable_amount: '100.00',
              payment_term_months: 1,
              due_month: '2027-01'
            }
          ]
        }
      ]
    }
  });
  const message = '该单位有扣款或重复应付尚未冲减，本次最多可付 90.00 元，请调整金额。';
  const post = vi
    .spyOn(apiClient, 'post')
    .mockRejectedValueOnce(
      new AxiosError('conflict', undefined, undefined, undefined, {
        status: 409,
        data: { error: { code: 'PARTY_NET_AMOUNT_EXCEEDED', message } }
      } as AxiosResponse)
    )
    .mockResolvedValueOnce({ data: { data: { id: 'app-1', number: 'FKSQ1' } } });
  const { wrapper } = await mountFinance(SupplierPaymentApplicationForm as Component, {
    props: { initialSupplier: 'supplier-1', suppliers: [supplier], loadingSuppliers: false }
  });
  try {
    await wrapper.get('.month-toggle').trigger('click');
    await wrapper.get('.month-row input[type="checkbox"]').setValue(true);
    const form = wrapper.get('[id="supplier-payment-application"]');
    await form.trigger('submit');
    await flushPromises();
    expect(wrapper.text()).toContain(message);
    expect(wrapper.text()).not.toContain('刷新可申请额');
    await wrapper.get('input[aria-label="CGYF1 本次申请金额"]').setValue('90.00');
    await form.trigger('submit');
    await flushPromises();
    expect(post.mock.calls[1]?.[1]).toMatchObject({ lines: [{ payable_id: 'manual-1', amount: '90.00' }] });
    expect(wrapper.emitted('saved')).toEqual([['app-1']]);
  } finally {
    wrapper.unmount();
    get.mockRestore();
    post.mockRestore();
  }
});
