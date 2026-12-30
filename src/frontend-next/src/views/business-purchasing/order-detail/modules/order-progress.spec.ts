import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { OrderDetail } from '@/types/businessPurchasing';
import OrderFlow from './order-flow.vue';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { is_superuser: true }, hasPermission: () => true }) }));

const step = { state: 'todo', note: '', percent: null, late: false };
const STEPS = ['supplier', 'contract', 'signed', 'review', 'pay', 'ship', 'invoice'];
const order = (changes: object = {}) =>
  ({
    id: 'o1',
    order_no: 'T1',
    supplier: 's1',
    supplier_name: '一号工厂',
    imported_from: '',
    contracts: [],
    contract_outdated: false,
    review: { status: 'APPROVED', files: [], reviewers: [] },
    people: {},
    products: [],
    steps: Object.fromEntries(STEPS.map(key => [key, step])),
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

let wrapper: ReturnType<typeof mount<typeof OrderFlow>>;
function open(changes: object = {}) {
  wrapper = mount(OrderFlow, {
    props: { order: order(changes), etag: 'e', busy: '' },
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
/** 操作栏下拉里的那些 */
const labels = () => wrapper.vm.actions.map(row => row.label);
const act = async (label: string) => {
  wrapper.vm.actions.find(row => row.label === label)!.run();
  await flushPromises();
};
const body = () => document.body.textContent;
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
    await press('付款');
    expect(body()).toMatch(/还欠\s*5,001\.00/);
    await act('申请定金');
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
    await act('申请尾款');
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
    await act('登记出货');
    expect(document.querySelector<HTMLInputElement>('[aria-label="出货数量"]')!.value).toBe('180');
    vi.mocked(api.addOrderRecord).mockResolvedValue({ data: order(), etag: 'e' });
    await press('保存');
    const [id, kind, sent] = vi.mocked(api.addOrderRecord).mock.calls[0];
    expect([id, kind, sent.body.batch, sent.body.quantity]).toEqual(['o1', 'shipment', 'b2', 180]);
  });

  it('出货记录：一次一条，写着累计；和交期排在一起，过了交期没出齐的标出来', async () => {
    const shipment = (id: string, shipped_on: string, quantity: number, note = '') => ({
      id,
      shipped_on,
      quantity,
      batch: null,
      note,
      by: '跟单甲'
    });
    const shipments = [shipment('s1', '2026-01-10', 200), shipment('s2', '2026-02-03', 100, '第二车')];
    open({ shipments, row: { shipped: 300, difference: -203, invoice: 'MISSING', delivery_on: '2026-01-31' } });
    expect(labels()).toContain('出货记录');
    await act('出货记录');
    const line = [...document.querySelectorAll('[aria-label="出货记录"] li')];
    expect(line.map(item => item.textContent?.replace(/\s+/g, ''))).toEqual([
      '2026-01-10出200累计200跟单甲登记删除',
      '2026-01-31交期，要出503，还差203',
      '2026-02-03出100累计300第二车，跟单甲登记删除'
    ]);
    expect(line[1].className).toContain('is-late');
  });

  it('登记完一次出货，接着看出货记录', async () => {
    open();
    expect(labels()).not.toContain('出货记录');
    await act('登记出货');
    vi.mocked(api.addOrderRecord).mockResolvedValue({ data: order(), etag: 'e' });
    await press('保存');
    expect(document.querySelector('[role="dialog"][aria-label="出货记录 T1"]')).not.toBeNull();
  });

  it('扣款记成负数，要写原因', async () => {
    open();
    await act('扣款、加款');
    await fill('金额', '50');
    await press('保存');
    expect(document.body.textContent).toContain('请填写原因');
    await fill('原因或备注', '少 3 个');
    vi.mocked(api.addOrderRecord).mockResolvedValue({ data: order(), etag: 'e' });
    await press('保存');
    expect(vi.mocked(api.addOrderRecord).mock.calls[0][2].body).toMatchObject({ amount: -50, reason: '少 3 个' });
  });

  it('出少了标出来；付清、不含税、取消的说法对', async () => {
    open({ row: { shipped: 500, difference: -3, invoice: 'UNTAXED', delivery_on: null }, taxed: false });
    await press('出货');
    expect(body()).toMatch(/还差\s*3/);
    await press('收票');
    expect(body()).toContain('不含税');
    expect(labels()).not.toContain('登记发票');
    wrapper.unmount();
    const money = { ...order().money, owing: '0.00', available: '0.00', paid: '1000.20', refunded: '1000.20' };
    open({ status: 'CANCELLED', money, allowed_actions: ['refund'] });
    await press('付款');
    expect(body()).toMatch(/供应商退了\s*1,000\.20/);
    expect(labels()).toEqual(['供应商退款']);
  });

  it('下拉只列现在能办的，照先后排；草稿看不了付款', () => {
    open({
      status: 'DRAFT',
      supplier: null,
      allowed_actions: ['edit', 'generate', 'choose_supplier']
    });
    expect(labels()).toEqual(['选供应商']);
    expect(button('付款')!.disabled).toBe(true);
    wrapper.unmount();
    open({ status: 'DRAFT', allowed_actions: ['edit', 'generate'] });
    expect(labels()).toEqual(['生成合同']);
    wrapper.vm.actions[0].run();
    expect(wrapper.emitted('generate')).toHaveLength(1);
    wrapper.unmount();
    const version = { version_number: 2, signed: [] };
    open({
      contracts: [version],
      review: { status: '', files: [], reviewers: [] },
      allowed_actions: ['submit_review', 'record', 'download']
    });
    expect(labels()).toEqual(['上传盖章合同', '登记出货', '登记发票', '扣款、加款']);
    wrapper.vm.downloads[0].run();
    expect(wrapper.emitted('download')).toEqual([[2, 'pdf']]);
  });

  it('线上每一步写着办完的时间，没办完的写等几天', () => {
    const steps = {
      ...order().steps,
      contract: { ...step, state: 'done', on: '2026-12-30T06:19:00Z' },
      signed: { ...step, state: 'now', note: '等 3 天', on: null },
      ship: { ...step, state: 'now', note: '出了 39%', percent: 39, on: '2027-01-15' }
    };
    open({ steps });
    const rows = wrapper.findAll('.flow li').map(item => item.find('small:last-child').text());
    expect(rows).toEqual(['', '2026-12-30 14:19', '等 3 天', '', '', '出了 39% 2027-01-15', '']);
  });

  it('轮到我批、等我付的，也在下拉里', () => {
    const row = {
      id: 'p1',
      kind: 'DEPOSIT',
      kind_label: '定金',
      status: 'PENDING',
      steps: [],
      receipts: [],
      payer: null
    };
    open({ payments: [{ ...row, allowed_actions: ['approve', 'reject'] }], allowed_actions: [] });
    expect(labels()).toEqual(['审批定金']);
    wrapper.unmount();
    open({ payments: [{ ...row, status: 'APPROVED', allowed_actions: ['pay'] }], allowed_actions: [] });
    expect(labels()).toEqual(['登记付定金']);
  });

  it('旧合同只能存盖章合同，前面几步点不开', async () => {
    open({ imported_from: '旧.xls', status: 'COMPLETED', allowed_actions: ['submit_review', 'record'] });
    expect(labels()).toEqual(['存盖章合同', '登记出货', '登记发票']);
    expect(button('审核')!.disabled).toBe(true);
    await act('存盖章合同');
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain('盖章');
  });

  it('办完一步，窗口关上', async () => {
    const files = [{ id: 'f1', name: '章.png', content_type: 'image/png', url: '/f1' }];
    open({
      contracts: [{ version_number: 1, signed: [] }],
      review: { status: 'PENDING', files, reviewers: [], sent_by: '采购' },
      allowed_actions: ['review_approve', 'review_reject']
    });
    await act('审核盖章合同');
    vi.mocked(api.reviewContract).mockResolvedValue({ data: order(), etag: 'e2' });
    await press('通过');
    expect(wrapper.emitted('changed')).toHaveLength(1);
    expect(document.querySelector<HTMLElement>('.app-window-overlay')!.style.display).toBe('none');
  });
});
