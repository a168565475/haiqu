import { flushPromises } from '@vue/test-utils';
import { ElOption, ElSelect } from 'element-plus';
import { expect, it, vi } from 'vitest';
import {
  fetchSupplierLedger,
  fetchSupplierLedgerEntries,
  fetchSupplierLedgerOptions,
  fetchSupplierPaymentOptions
} from '@/api/financeSupplierLedger';
import type { SupplierLedgerOption } from '@/types/financeSupplierLedger';
import SupplierSettlementForm from '../shared/settlement/settlement-form.vue';
import { mountFinance } from '../shared/spec-support';
import FinanceSupplierLedgerView from './index.vue';

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    identityReady: true,
    identityGeneration: 0,
    user: null,
    hasPermission: (permission: string) =>
      ['finance.view_supplierledger', 'finance.add_supplierpayment'].includes(permission)
  })
}));
vi.mock('@/api/financeSupplierLedger', async importOriginal => ({
  ...(await importOriginal<typeof import('@/api/financeSupplierLedger')>()),
  fetchSupplierLedger: vi.fn(),
  fetchSupplierLedgerEntries: vi.fn(),
  fetchSupplierLedgerOptions: vi.fn(),
  fetchSupplierPaymentOptions: vi.fn()
}));

async function setupLedger(supplierId?: string, factory?: SupplierLedgerOption) {
  const suppliers = [
    { id: 'supplier-1', supplier_name: '华东管材', supplier_number: 'GYS01' },
    { id: 'supplier-2', supplier_name: '华南五金', supplier_number: 'GYS02' }
  ];
  vi.mocked(fetchSupplierLedgerOptions).mockResolvedValue(factory ? [...suppliers, factory] : suppliers);
  vi.mocked(fetchSupplierPaymentOptions).mockResolvedValue({
    suppliers: factory?.can_settle ? [...suppliers, factory] : suppliers,
    accounts: []
  });
  vi.mocked(fetchSupplierLedger).mockResolvedValue({
    data: [],
    meta: { page: 1, page_size: 50, total: 0, total_pages: 1 }
  });
  const { wrapper } = await mountFinance(FinanceSupplierLedgerView, {
    name: 'finance-supplier-ledger',
    names: ['finance-purchase-payables'],
    url: `/list?month=2026-12${supplierId ? `&supplier_id=${supplierId}` : ''}`
  });
  return wrapper;
}

it('供应商下拉直接列出有往来记录的选项', async () => {
  const wrapper = await setupLedger();
  try {
    await flushPromises();
    const select = wrapper.getComponent(ElSelect);
    await select.get('.el-select__wrapper').trigger('click');
    const options = select.findAllComponents(ElOption);
    expect(options.map(option => option.props('label'))).toEqual(['华东管材', '华南五金']);
    await options[1]!.trigger('click');
    expect(select.text()).toContain('华南五金');
    await wrapper.get('form[aria-label="往来明细筛选"]').trigger('submit');
    await flushPromises();
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-12', supplier_id: 'supplier-2', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
  } finally {
    wrapper.unmount();
  }
});

it.each([undefined, 'supplier-1'])('登记付款直接列出有往来记录的选项（预选 %s）', async supplierId => {
  const wrapper = await setupLedger(supplierId);
  try {
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '登记付款')!
      .trigger('click');
    await flushPromises();
    const select = wrapper.getComponent(SupplierSettlementForm).getComponent(ElSelect);
    if (supplierId) expect(select.text()).toContain('华东管材');
    await select.get('.el-select__wrapper').trigger('click');
    const options = select.findAllComponents(ElOption);
    expect(options.map(option => option.props('label'))).toEqual(['华东管材', '华南五金']);
    await options[1]!.trigger('click');
    expect(select.props('modelValue')).toBe('supplier-2');
    expect(select.text()).toContain('华南五金');
  } finally {
    wrapper.unmount();
  }
});

it('同名加工厂按加工厂编号筛选，并可从明细回到手录应付', async () => {
  const factory: SupplierLedgerOption = {
    id: 'supplier-1',
    party_type: 'FACTORY',
    supplier_name: '华东管材',
    supplier_number: 'JG01'
  };
  const wrapper = await setupLedger(undefined, factory);
  try {
    await flushPromises();
    const select = wrapper.getComponent(ElSelect);
    await select.get('.el-select__wrapper').trigger('click');
    const factoryOption = select.findAllComponents(ElOption).find(row => row.props('label') === '华东管材（加工厂）')!;
    await factoryOption.trigger('click');
    await wrapper.get('form[aria-label="往来明细筛选"]').trigger('submit');
    await flushPromises();
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-12', factory_id: 'supplier-1', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
    expect(wrapper.findAll('button').some(row => row.text() === '登记付款')).toBe(false);
    vi.mocked(fetchSupplierLedgerEntries).mockResolvedValue({
      data: [
        {
          id: 'line-1',
          entry_kind: 'MANUAL',
          type_display: '手录应付',
          business_date: '2026-12-03',
          outsource_payable_id: null,
          order_number: '',
          document_id: null,
          payable_id: null,
          manual_id: 'manual-1',
          source_number: '货-268',
          number: 'SL-100',
          status: 'CONFIRMED',
          status_display: '已确认',
          amount: '80.00',
          paid_amount: null,
          offset_amount: null,
          inbound_date: null,
          confirmed_date: '2026-12-03',
          confirmed_by: '财务',
          purchase_order_id: null,
          purchase_order_number: '',
          inbound_id: null,
          inbound_number: '',
          production_task_id: null,
          production_task_number: '',
          material: '加工件',
          specification: '',
          quantity: '10',
          unit: '件',
          unit_price: '8'
        }
      ],
      meta: { supplier_name: '华东管材', page: 1, page_size: 50, total: 1, total_pages: 1 }
    });
    await wrapper.vm.$router.push({
      name: 'finance-supplier-ledger',
      query: { month: '2026-12', detail: 'factory:supplier-1' }
    });
    await flushPromises();
    expect(fetchSupplierLedgerEntries).toHaveBeenLastCalledWith(
      { month: '2026-12', factory_id: 'supplier-1', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
    const link = wrapper.findAll('a').find(element => element.text() === 'SL-100');
    expect(link?.attributes('href')).toBe('/finance-purchase-payables?source=manual&manual_id=manual-1');
  } finally {
    wrapper.unmount();
  }
});

it('有已确认外发应付的加工厂可从往来登记付款，预选本厂而非同名材料商', async () => {
  const factory: SupplierLedgerOption = {
    id: 'supplier-1',
    party_type: 'FACTORY',
    supplier_name: '华东管材',
    supplier_number: 'JG01',
    can_settle: true
  };
  const wrapper = await setupLedger(undefined, factory);
  try {
    await wrapper.vm.$router.push({
      name: 'finance-supplier-ledger',
      query: { month: '2026-12', factory_id: factory.id }
    });
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '登记付款')!
      .trigger('click');
    await flushPromises();
    const select = wrapper.getComponent(SupplierSettlementForm).getComponent(ElSelect);
    expect(select.props('modelValue')).toBe('factory:supplier-1');
    expect(select.text()).toContain('华东管材（加工厂）');
  } finally {
    wrapper.unmount();
  }
});

it('单位类型和只看有欠款由接口筛选，切换后回到第一页', async () => {
  const wrapper = await setupLedger();
  try {
    await wrapper.vm.$router.push({ name: 'finance-supplier-ledger', query: { month: '2026-12', page: '2' } });
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '加工厂')!
      .trigger('click');
    await flushPromises();
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-12', party_type: 'FACTORY', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
    await wrapper.get('input[type="checkbox"]').setValue(true);
    await flushPromises();
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-12', party_type: 'FACTORY', with_balance: true, page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
  } finally {
    wrapper.unmount();
  }
});

it('筛不到往来单位时可清除筛选并保留月份，本来没有数据时不提示清除', async () => {
  const wrapper = await setupLedger('supplier-1');
  const clear = () => wrapper.findAll('button').find(button => button.text() === '清除筛选');
  try {
    await wrapper.vm.$router.push({
      name: 'finance-supplier-ledger',
      query: { month: '2026-11', supplier_id: 'supplier-1', party_type: 'FACTORY', with_balance: '1' }
    });
    await flushPromises();
    expect(wrapper.text()).toContain('没有匹配的往来单位');
    await clear()!.trigger('click');
    await flushPromises();
    expect(fetchSupplierLedger).toHaveBeenLastCalledWith(
      { month: '2026-11', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
    expect(wrapper.text()).toContain('暂无往来记录');
    expect(clear()).toBeUndefined();
  } finally {
    wrapper.unmount();
  }
});
