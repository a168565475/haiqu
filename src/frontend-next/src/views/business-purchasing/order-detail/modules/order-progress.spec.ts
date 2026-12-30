import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { OrderDetail } from '@/types/businessPurchasing';
import OrderProgress from './order-progress.vue';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }));

const order = (changes: object = {}) =>
  ({
    id: 'o1',
    status: 'ACTIVE',
    taxed: true,
    deposit_amount: '1000.20',
    has_account: true,
    totals: { quantity: 503, cartons: '0', amount: '5001.00' },
    row: { shipped: 0, difference: null, invoice: 'MISSING' },
    money: {
      goods: '5001.00',
      adjusted: '0.00',
      payable: '5001.00',
      paid: '0.00',
      refunded: '0.00',
      owing: '5001.00',
      in_flight: '0.00',
      available: '5001.00',
      invoiced: '0.00'
    },
    payments: [],
    shipments: [],
    batch_progress: [],
    invoices: [],
    adjustments: [],
    allowed_actions: ['apply', 'record', 'refund'],
    ...changes
  }) as unknown as OrderDetail;

let wrapper: ReturnType<typeof mount>;
function open(changes: object = {}) {
  wrapper = mount(OrderProgress, {
    props: { order: order(changes) },
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
}
const button = (text: string) =>
  [...document.querySelectorAll('button')].find(item => item.textContent?.trim() === text);
const press = async (text: string) => {
  button(text)!.click();
  await flushPromises();
};
const fill = async (label: string, value: string) => {
  const field = document.querySelector<HTMLInputElement | HTMLTextAreaElement>(`[aria-label="${label}"]`)!;
  field.value = value;
  field.dispatchEvent(new Event('input'));
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.newSubmitKey).mockReturnValue('key');
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
});

describe('订单走到哪了', () => {
  it('申请定金：金额带好，超过欠的不提交', async () => {
    open();
    expect(wrapper.text()).toContain('还欠 5,001.00');
    await press('申请定金');
    expect(document.querySelector<HTMLInputElement>('[aria-label="申请金额"]')!.value).toBe('1000.20');
    await fill('申请金额', '6000');
    await press('提交申请');
    expect(document.body.textContent).toContain('最多还能申请 5,001.00');
    expect(api.applyOrderPayment).not.toHaveBeenCalled();
    await fill('申请金额', '1,000.20');
    vi.mocked(api.applyOrderPayment).mockResolvedValue({ data: order(), etag: 'e' });
    await press('提交申请');
    expect(api.applyOrderPayment).toHaveBeenCalledWith(
      'o1',
      { kind: 'DEPOSIT', amount: '1000.20', note: '', account: null },
      'key'
    );
    expect(wrapper.emitted('changed')).toHaveLength(1);
  });

  it('供应商没有收款账户，申请时一起填', async () => {
    open({ has_account: false });
    await press('申请尾款');
    await press('提交申请');
    expect(document.body.textContent).toContain('户名、开户行、账号三样都要填');
    await fill('收款账号', '6222');
    await fill('户名', '一号工厂');
    await fill('开户行', '测试银行');
    vi.mocked(api.applyOrderPayment).mockResolvedValue({ data: order(), etag: 'e' });
    await press('提交申请');
    expect(vi.mocked(api.applyOrderPayment).mock.calls[0][1]).toMatchObject({
      kind: 'BALANCE',
      account: { holder: '一号工厂', bank: '测试银行', number: '6222' }
    });
  });

  it('登记出货：分批的默认选没出完的那批，数量是还差多少', async () => {
    open({
      batch_progress: [
        { id: 'b1', delivery_on: '2027-01-01', quantity: 100, shipped: 100 },
        { id: 'b2', delivery_on: '2027-02-01', quantity: 300, shipped: 120 }
      ]
    });
    await press('登记出货');
    expect(document.querySelector<HTMLInputElement>('[aria-label="出货数量"]')!.value).toBe('180');
    vi.mocked(api.addOrderRecord).mockResolvedValue({ data: order(), etag: 'e' });
    await press('保存');
    const [id, kind, { body }] = vi.mocked(api.addOrderRecord).mock.calls[0];
    expect([id, kind, body.batch, body.quantity]).toEqual(['o1', 'shipment', 'b2', 180]);
  });

  it('扣款记成负数，要写原因', async () => {
    open();
    await press('扣款、加款');
    await fill('金额', '50');
    await press('保存');
    expect(document.body.textContent).toContain('请填写原因');
    await fill('原因或备注', '少 3 个');
    vi.mocked(api.addOrderRecord).mockResolvedValue({ data: order(), etag: 'e' });
    await press('保存');
    expect(vi.mocked(api.addOrderRecord).mock.calls[0][2].body).toMatchObject({ amount: -50, reason: '少 3 个' });
  });

  it('出少了标出来；付清、不含税、取消的说法对', () => {
    open({ row: { shipped: 500, difference: -3, invoice: 'UNTAXED' }, taxed: false });
    expect(wrapper.text()).toContain('还差 3');
    expect(wrapper.text()).toContain('不含税');
    expect(button('登记发票')).toBeUndefined();
    wrapper.unmount();
    const money = { ...order().money, owing: '0.00', available: '0.00', paid: '1000.20', refunded: '1000.20' };
    open({ status: 'CANCELLED', money, allowed_actions: ['refund'] });
    expect(wrapper.text()).toContain('供应商退了 1,000.20');
    expect(button('申请尾款')).toBeUndefined();
    expect(button('供应商退款')).toBeDefined();
  });
});
