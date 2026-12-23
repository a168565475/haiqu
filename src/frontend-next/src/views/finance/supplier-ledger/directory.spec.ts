import { flushPromises } from '@vue/test-utils';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchLedgerDirectory, fetchLedgerDirectoryEntries } from '@/api/financeLedgerDirectory';
import { fetchSupplierLedger } from '@/api/financeSupplierLedger';
import type { DirectoryAccount, DirectoryEntriesResponse, DirectoryYear } from '@/types/financeLedgerDirectory';
import { mountFinance } from '../shared/spec-support';
import FinanceSupplierLedgerView from './index.vue';

const role = vi.hoisted(() => ({ allowed: true }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    identityReady: true,
    identityGeneration: 2,
    user: null,
    hasPermission: (code: string) => code === 'finance.view_supplierledger' && role.allowed
  })
}));
vi.mock('@/api/financeLedgerDirectory', () => ({
  fetchLedgerDirectory: vi.fn(),
  fetchLedgerDirectoryEntries: vi.fn()
}));
vi.mock('@/api/financeSupplierLedger', () => ({
  fetchSupplierLedger: vi.fn(),
  fetchSupplierLedgerEntries: vi.fn(),
  fetchSupplierLedgerOptions: vi.fn().mockResolvedValue([])
}));

const year: DirectoryYear = {
  goods: '110',
  source_goods: '110',
  invoiced: '0',
  dated_invoiced: '80',
  paid: '90',
  source_paid: '60',
  balance: '20',
  source_balance: '50'
};
const settlement = {
  requested: '12',
  source_paid: '10',
  planned: '10',
  paid: '0',
  note: null,
  month_paid: '20',
  review_note: '本月还有另一笔实付',
  source_matches: 'A001!T19'
};
const totals = { payable: '40', settlements: { '2026-11': settlement, '2026-12': settlement } };
const record: DirectoryAccount = {
  code: 'A001',
  name: '甲加工厂',
  category: '加工厂',
  material: '布料',
  terms: '1个月',
  note: null,
  years: { '2024': year, '2025': year, '2026': year },
  months: { '2026-01': '0', '2026-08': '110' },
  payable: '20',
  settlements: { '2026-11': settlement, '2026-12': settlement },
  row_count: 2,
  source_row: 4,
  party_type: 'FACTORY',
  party_id: 'test-factory',
  party_number: 'JG01'
};
const row = {
  source_row: 4,
  business_date: '2026-01-01',
  source_business_date: '2026-01-01',
  document_number: '单1',
  task_number: '任务1',
  item: '钢管',
  specification: null,
  color: '灰',
  shape: '弯',
  length: '16',
  width: '0.6',
  stock_length: '585',
  quantity: '10',
  quantity_label: '数量/支',
  measure_label: '重量',
  measure: '5',
  unit_price: '11',
  goods: '110',
  balance_goods: '110',
  balance_basis: 'O',
  invoice_date: '2026-01-02',
  invoice_number: '发票1',
  invoiced: '80',
  payment_date: '2026-08-07',
  source_payment_date: '2026-06-07',
  paid: '90',
  fee: null,
  balance: '20',
  note: '纸单',
  review_note: '实付日期已核对',
  handling: '拟补'
};
const page: DirectoryEntriesResponse = {
  data: [row],
  meta: { code: 'A001', name: '甲加工厂', page: 1, page_size: 50, total: 1, total_pages: 1 }
};
const openView = (query: Record<string, string> = { view: 'directory' }) =>
  mountFinance(FinanceSupplierLedgerView, {
    name: 'finance-supplier-ledger',
    url: `/list?${new URLSearchParams(query)}`
  });

describe('财务往来原表目录', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    role.allowed = true;
    vi.mocked(fetchLedgerDirectory).mockResolvedValue({
      data: [record, { ...record, code: 'A002', name: '乙材料商', party_id: null }],
      meta: {
        total: 2,
        source_name: '应付款测试.xlsx',
        source_sha256: 'test',
        reserved_codes: ['A003', 'A004'],
        totals
      }
    });
    vi.mocked(fetchLedgerDirectoryEntries).mockResolvedValue(page);
  });

  it('无参数展示原目录，保留空格和零、原表与核对金额，按月进入该户明细', async () => {
    const { wrapper, router } = await openView();
    try {
      const table = wrapper.get('table[aria-label="供应商往来目录"]');
      expect(table.findAll('tbody tr th').map(el => el.text())).toEqual(['甲加工厂', '乙材料商']);
      expect(wrapper.text()).not.toMatch(/编号|空号|A00\d/);
      expect(wrapper.findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))).toEqual([
        '甲加工厂',
        '乙材料商'
      ]);
      const first = table.get('tbody tr');
      expect(first.get('[title="2026 年 1 月货款"]').text()).toBe('0.00');
      expect(first.find('[title="2026 年 2 月货款"]').exists()).toBe(false);
      expect(first.text()).toContain('原表 60.00');
      expect(first.text()).toContain('按开票日期 80.00');
      expect(wrapper.get('footer').text()).toContain('应付账款合计 40.00 元');
      expect(fetchSupplierLedger).not.toHaveBeenCalled();
      await first.get('[title="2026 年 8 月货款"]').trigger('click');
      await flushPromises();
      expect(router.currentRoute.value.query).toMatchObject({
        a_code: 'A001',
        a_year: '2026',
        a_month: '08',
        a_kind: 'goods'
      });
      expect(fetchLedgerDirectoryEntries).toHaveBeenLastCalledWith(
        'A001',
        expect.objectContaining({ year: '2026', month: '08', kind: 'goods' }),
        expect.any(AbortSignal)
      );
      const detail = wrapper.get('table[aria-label="往来单位逐笔明细"]');
      expect(wrapper.get('h1').text()).toBe('甲加工厂');
      expect(detail.get('tbody th').text()).toBe('4');
      expect(wrapper.text()).not.toContain('A001');
      for (const text of ['任务1', '16', '0.6', '585', '数量/支', '发票1', '2026-08-07', '原表 2026-06-07'])
        expect(detail.text()).toContain(text);
      const erpLink = wrapper.findAll('a').find(el => el.text() === '查看该户 ERP 往来')!;
      expect(erpLink.attributes('href')).toContain('factory_id=test-factory');
      expect(erpLink.attributes('href')).toContain('a_code=A001');
      await wrapper
        .findAll('button')
        .find(el => el.text() === '返回往来目录')!
        .trigger('click');
      await flushPromises();
      expect(wrapper.find('table[aria-label="供应商往来目录"]').exists()).toBe(true);
      await wrapper.get('button[title="乙材料商"]').trigger('click');
      await flushPromises();
      expect(wrapper.get('h1').text()).toBe('乙材料商');
      expect(fetchLedgerDirectoryEntries).toHaveBeenLastCalledWith('A002', expect.anything(), expect.any(AbortSignal));
    } finally {
      wrapper.unmount();
    }
  });

  it('年开票差异展示两种原值，查原行不改变期间，未认领档案不提供ERP链接', async () => {
    vi.mocked(fetchLedgerDirectoryEntries).mockResolvedValue({
      ...page,
      meta: { ...page.meta, code: 'A002', name: '乙材料商', directory_invoiced: '0', detail_invoiced: '80' }
    });
    const { wrapper } = await openView({ a_code: 'A002', a_kind: 'invoice', a_year: '2026' });
    try {
      expect(wrapper.text()).toContain('目录开票 0.00 元');
      expect(wrapper.text()).toContain('按开票日期合计 80.00 元');
      expect(wrapper.text()).not.toContain('查看该户 ERP 往来');
      await wrapper.get('[aria-label="查询原表明细"]').setValue('4');
      await wrapper.get('form').trigger('submit');
      await flushPromises();
      expect(fetchLedgerDirectoryEntries).toHaveBeenLastCalledWith(
        'A002',
        expect.objectContaining({ year: '2026', kind: 'invoice', q: '4' }),
        expect.any(AbortSignal)
      );
    } finally {
      wrapper.unmount();
    }
  });

  it('目录无开票金额时保留空白，仅非零票日合计提供差异下钻', async () => {
    const account = {
      ...record,
      years: {
        '2024': { ...year, invoiced: null, dated_invoiced: '0' },
        '2025': { ...year, invoiced: null, dated_invoiced: '80' },
        '2026': { ...year, invoiced: '0', dated_invoiced: '0' }
      }
    };
    vi.mocked(fetchLedgerDirectory).mockResolvedValue({
      data: [account],
      meta: { total: 1, source_name: '应付款测试.xlsx', source_sha256: 'test', reserved_codes: [], totals }
    });
    const { wrapper, router } = await openView();
    try {
      expect(wrapper.text()).not.toContain('按开票日期 0.00');
      expect(wrapper.find('[title="2024 年开票"]').exists()).toBe(false);
      expect(wrapper.get('[title="2026 年开票"]').text()).toBe('0.00');
      await wrapper
        .findAll('button')
        .find(el => el.text() === '按开票日期 80.00')!
        .trigger('click');
      await flushPromises();
      expect(router.currentRoute.value.query).toMatchObject({ a_code: 'A001', a_year: '2025', a_kind: 'invoice' });
    } finally {
      wrapper.unmount();
    }
  });

  it('权限不足时不读取财务目录和原行', async () => {
    role.allowed = false;
    const { wrapper } = await openView({ a_code: 'A001' });
    try {
      expect(wrapper.text()).toContain('无权查看供应商往来明细');
      expect(fetchLedgerDirectory).not.toHaveBeenCalled();
      expect(fetchLedgerDirectoryEntries).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
    }
  });

  it('点付款栏实付保留本栏和整月两数，并给出原行依据', async () => {
    const { wrapper, router } = await openView();
    try {
      await wrapper.get('tbody tr').get('[title="11 月实付明细"]').trigger('click');
      await flushPromises();
      expect(router.currentRoute.value.query).toMatchObject({ a_settlement: '11', a_month: '11', a_kind: 'payment' });
      expect(wrapper.text()).toContain('目录付款栏实付 0.00 元，按实际付款日期当月合计 20.00 元');
      expect(wrapper.text()).toContain('原表单元格 T19');
      expect(wrapper.text()).not.toContain('A001');
    } finally {
      wrapper.unmount();
    }
  });
});
