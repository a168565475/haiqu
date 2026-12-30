import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { Payment } from '@/types/businessPurchasing';
import PaymentList from './index.vue';

const route = vi.hoisted(() => ({ name: 'biz-payments', path: '/x', fullPath: '/x', params: {}, query: {}, meta: {} }));
vi.mock('vue-router', async original => ({
  ...(await original<object>()),
  useRoute: () => route,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), currentRoute: { value: route } })
}));
vi.mock('@/api/businessPurchasing');

const payment = (changes: Partial<Payment>): Payment => ({
  id: 'p1',
  etag: 'e',
  kind: 'DEPOSIT',
  kind_label: '定金',
  status: 'PENDING',
  status_label: '等审批',
  amount: '1000.20',
  note: '',
  warnings: ['正本合同还没收到'],
  order_id: 'o1',
  sample_id: null,
  source_no: 'T1',
  product_name: '折叠椅',
  buyer_name: '甲',
  supplier_name: '一号工厂',
  payee: { holder: '一号', bank: '测试银行', number: '****3333' },
  applied_by: '业务甲',
  applied_at: '2026-12-29T02:00:00Z',
  decided_by: '',
  decided_at: null,
  reason: '',
  paid_on: null,
  paid_by: '',
  receipts: [],
  robot_error: '',
  approval_error: '',
  in_dingtalk: false,
  allowed_actions: ['approve', 'reject'],
  ...changes
});
const page = (row: Payment) => ({
  data: [row],
  meta: { page: 1, page_size: 20, total: 1, total_pages: 1 },
  counts: { PENDING: 3, APPROVED: 1 }
});

let wrapper: ReturnType<typeof mount>;
async function open(row: Payment) {
  vi.mocked(api.fetchBizPayments).mockResolvedValue(page(row));
  wrapper = mount(PaymentList, {
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { RouterLink: { template: '<a><slot /></a>' } } }
  });
  await flushPromises();
}
const press = async (text: string) => {
  [...document.querySelectorAll('button')].find(item => item.textContent?.trim() === text)!.click();
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  setActivePinia(createPinia());
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('付款', () => {
  it('标签上有几笔；同意、退回', async () => {
    await open(payment({}));
    expect(wrapper.text()).toContain('等审批 3');
    expect(wrapper.text()).toContain('正本合同还没收到');
    vi.mocked(api.actOnPayment).mockResolvedValue(payment({ status_label: '等付款' }));
    await press('同意');
    expect(vi.mocked(api.actOnPayment).mock.calls[0].slice(1)).toEqual(['approve', {}]);
    vi.spyOn(ElMessageBox, 'prompt').mockResolvedValue({ value: '金额不对' } as never);
    await press('退回');
    expect(vi.mocked(api.actOnPayment).mock.calls[1].slice(1)).toEqual(['reject', { reason: '金额不对' }]);
    expect(api.fetchBizPayments).toHaveBeenCalledTimes(3);
  });

  it('没发到群里的，看得到原因，能重发', async () => {
    await open(payment({ status: 'APPROVED', robot_error: '连不上钉钉', allowed_actions: ['withdraw', 'resend'] }));
    expect(wrapper.text()).toContain('没发到钉钉群：连不上钉钉');
    vi.mocked(api.actOnPayment).mockResolvedValue(payment({ status_label: '等付款' }));
    await press('重发到群');
    expect(vi.mocked(api.actOnPayment).mock.calls[0].slice(1)).toEqual(['resend', {}]);
  });

  it('登记付款带上日期', async () => {
    await open(payment({ status: 'APPROVED', allowed_actions: ['pay'] }));
    await press('登记付款');
    expect(document.body.textContent).toContain('测试银行');
    vi.mocked(api.actOnPayment).mockResolvedValue(payment({ status: 'PAID' }));
    await press('已经付了');
    const [, action, body] = vi.mocked(api.actOnPayment).mock.calls[0];
    expect(action).toBe('pay');
    expect(body).toMatchObject({ paid_on: expect.stringMatching(/^\d{4}-\d\d-\d\d$/), file_ids: [] });
  });
});
