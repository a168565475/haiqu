import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus, { ElMessage } from 'element-plus';
import { AxiosError, type AxiosResponse } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/request';
import FinanceSupplierLedgerView from './supplier-ledger/index.vue';
import SupplierPaymentApplicationDetail from './supplier-payments/modules/application-detail.vue';

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    identityReady: true,
    identityGeneration: 0,
    user: null,
    hasPermission: (permission: string) =>
      ['finance.view_supplierledger', 'finance.view_supplierpayment'].includes(permission)
  })
}));

const application = {
  id: 'app-1',
  number: 'FKSQ-20270105-001',
  applied_on: '2027-01-05',
  supplier_id: 'supplier-1',
  factory_id: null,
  party_type: 'SUPPLIER',
  supplier_name: '华东管材',
  payee: '华东管材',
  amount: '907.18',
  paid_amount: '0.00',
  remaining_amount: '907.18',
  recorded_by_name: '财务',
  withdrawn_at: null,
  department_name: '财务部',
  note: '',
  withdrawal_reason: '',
  lines: [],
  payments: []
};
const ledgerPage = { data: [], meta: { supplier_name: '华东/管材', page: 1, page_size: 50, total: 0, total_pages: 1 } };
const saved: string[] = [];
let exportResult: () => Promise<unknown>;

beforeEach(() => {
  saved.length = 0;
  exportResult = async () => ({ data: new Blob(['xlsx']) });
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
  );
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:export'), revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function click(this: HTMLAnchorElement) {
    saved.push(this.download);
  });
  vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
    if (url.endsWith('/export/')) return exportResult() as never;
    if (url.includes('supplier-payment-applications'))
      return { data: { data: application }, headers: { etag: '"1"' } } as never;
    if (url.endsWith('entries/')) return { data: ledgerPage } as never;
    return { data: { data: [], meta: { page: 1, page_size: 50, total: 0, total_pages: 1 } } } as never;
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const exportButton = (wrapper: ReturnType<typeof mount>) =>
  wrapper.findAll('button').find(button => button.text() === '导出 Excel');
const exportCalls = () => vi.mocked(apiClient.get).mock.calls.filter(([url]) => url.endsWith('/export/'));

async function openLedger(query: Record<string, string>) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ name: 'finance-supplier-ledger', path: '/', component: FinanceSupplierLedgerView }]
  });
  await router.push({ name: 'finance-supplier-ledger', query });
  const wrapper = mount(FinanceSupplierLedgerView, { global: { plugins: [router, ElementPlus] } });
  await flushPromises();
  return wrapper;
}

async function openApplication() {
  const wrapper = mount(SupplierPaymentApplicationDetail, {
    props: { applicationId: 'app-1' },
    global: {
      plugins: [ElementPlus],
      stubs: { AppWindowDialog: { template: '<div><slot /><slot name="footer" /></div>' } }
    }
  });
  await flushPromises();
  return wrapper;
}

it('付款申请详情可导出申请单，文件名带申请单号', async () => {
  const wrapper = await openApplication();
  await exportButton(wrapper)!.trigger('click');
  await flushPromises();
  expect(exportCalls()).toEqual([
    ['/api/v1/finance/supplier-payment-applications/app-1/export/', { responseType: 'blob', timeout: 60000 }]
  ]);
  expect(saved).toEqual(['付款申请单-FKSQ-20270105-001.xlsx']);
  wrapper.unmount();
});

it.each([
  ['supplier-1', { supplier_id: 'supplier-1' }],
  ['factory:factory-1', { factory_id: 'factory-1' }]
])('单个往来单位可按当前月份导出对账单（%s）', async (detail, party) => {
  const wrapper = await openLedger({ month: '2026-12', detail });
  await exportButton(wrapper)!.trigger('click');
  await flushPromises();
  expect(exportCalls()).toEqual([
    [
      '/api/v1/finance/supplier-ledger/entries/export/',
      { params: { month: '2026-12', ...party }, responseType: 'blob', timeout: 60000 }
    ]
  ]);
  expect(saved).toEqual(['往来对账单-华东_管材-2026-12.xlsx']);
  wrapper.unmount();
});

it('月度汇总没有选定单位时不显示导出', async () => {
  const wrapper = await openLedger({ month: '2026-12' });
  expect(exportButton(wrapper)).toBeUndefined();
  wrapper.unmount();
});

it('导出中不重复提交，失败时显示服务器给出的原因', async () => {
  let fail!: (cause: unknown) => void;
  exportResult = () =>
    new Promise((_, reject) => {
      fail = reject;
    });
  const message = vi.spyOn(ElMessage, 'error').mockImplementation(() => ({ close() {} }) as never);
  const wrapper = await openApplication();
  await exportButton(wrapper)!.trigger('click');
  await exportButton(wrapper)?.trigger('click');
  expect(exportCalls()).toHaveLength(1);
  // jsdom 的 Blob 没有 text()，浏览器都有，这里补上。
  const body = JSON.stringify({ error: { message: '当前账号没有供应商付款查看权限。' } });
  const data = Object.assign(new Blob([body]), { text: async () => body });
  fail(new AxiosError('', '', undefined, undefined, { status: 403, data } as AxiosResponse));
  await flushPromises();
  await vi.waitFor(() => expect(message).toHaveBeenCalledWith('当前账号没有供应商付款查看权限。'));
  expect(saved).toEqual([]);
  wrapper.unmount();
});
