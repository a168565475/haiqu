import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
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
  payer: { id: 'b1', name: '甲' },
  cashiers: ['出纳'],
  steps: [
    { state: 'now', who: ['会计'], at: null, reason: '' },
    { state: 'later', who: ['老板'], at: null, reason: '' }
  ],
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
const buyer = (id: string, short_name: string) => ({ id, short_name, full_name: short_name, is_disabled: false });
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
  it('批的时候定哪家付，告诉他下一步等谁', async () => {
    vi.mocked(api.fetchBizOptions).mockResolvedValue({ buyers: [buyer('b1', '甲'), buyer('b2', '乙')] } as never);
    vi.mocked(api.fetchBizOrder).mockResolvedValue({
      data: { money: { payable: '5001.00', paid: '0.00', owing: '5001.00' }, row: {}, review: { files: [] } },
      etag: 'e'
    } as never);
    await open(payment({}));
    expect(wrapper.text()).toContain('等审批 3');
    expect(wrapper.text()).toContain('正本合同还没收到');
    expect(wrapper.text()).toContain('等 会计');
    await press('审批');
    expect(document.body.textContent).toContain('没有存盖章合同');
    // 应付 5001，这笔付完还欠多少
    expect(document.body.textContent).toContain('4,000.80');
    [...document.querySelectorAll<HTMLElement>('.el-radio')].find(item => item.textContent?.trim() === '乙')!.click();
    await flushPromises();
    const steps = [
      { state: 'done' as const, who: ['会计'], at: '2026-12-30T02:00:00Z', reason: '' },
      { state: 'now' as const, who: ['老板'], at: null, reason: '' }
    ];
    vi.mocked(api.actOnPayment).mockResolvedValue(payment({ steps }));
    await press('同意');
    expect(vi.mocked(api.actOnPayment).mock.calls[0].slice(1)).toEqual(['approve', { payer: 'b2' }]);
    expect(document.body.textContent).toContain('等 老板 批');
    expect(api.fetchBizPayments).toHaveBeenCalledTimes(2);
  });

  it('退回要写原因', async () => {
    vi.mocked(api.fetchBizOptions).mockRejectedValue(new Error('x'));
    vi.mocked(api.fetchBizOrder).mockRejectedValue(new Error('x'));
    await open(payment({}));
    await press('审批');
    await press('退回');
    await press('确认退回');
    expect(document.body.textContent).toContain('请填写退回的原因');
    expect(api.actOnPayment).not.toHaveBeenCalled();
    const field = document.querySelector<HTMLTextAreaElement>('textarea[aria-label="退回原因"]')!;
    field.value = '金额不对';
    field.dispatchEvent(new Event('input'));
    await flushPromises();
    vi.mocked(api.actOnPayment).mockResolvedValue(payment({ status: 'REJECTED', steps: [] }));
    await press('确认退回');
    expect(vi.mocked(api.actOnPayment).mock.calls[0].slice(1)).toEqual(['reject', { reason: '金额不对' }]);
  });

  it('没发到群里的，看得到原因，能重发', async () => {
    await open(payment({ status: 'APPROVED', robot_error: '连不上钉钉', allowed_actions: ['withdraw', 'resend'] }));
    expect(wrapper.text()).toContain('没发到钉钉群：连不上钉钉');
    vi.mocked(api.actOnPayment).mockResolvedValue(payment({ status_label: '等付款' }));
    await press('重发到群');
    expect(vi.mocked(api.actOnPayment).mock.calls[0].slice(1)).toEqual(['resend', {}]);
  });

  it('不归自己办的也能点开付款单看，签批栏写着谁签了、等谁', async () => {
    await open(
      payment({
        status: 'APPROVED',
        allowed_actions: [],
        steps: [{ state: 'done', who: ['会计'], at: '2026-12-30T02:00:00Z', reason: '' }]
      })
    );
    await press('查看');
    const signs = [...document.querySelectorAll('[aria-label="签批"] li')].map(item => item.textContent);
    expect(signs).toEqual(['申请业务甲提交12-29 10:00', '审批会计同意12-30 10:00', '付款出纳等付款']);
    expect(document.querySelector('[aria-label="签批"] [aria-current]')?.textContent).toContain('出纳');
    expect(
      [...document.querySelectorAll('.app-window-dialog__footer button')].map(item => item.textContent?.trim())
    ).toEqual(['关闭']);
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
