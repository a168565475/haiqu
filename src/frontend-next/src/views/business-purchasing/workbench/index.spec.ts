import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { BizWorkbench } from '@/types/businessPurchasing';
import { periodsOf, timelineOf, wan } from './overview';
import Workbench from './index.vue';

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('vue-router', async original => ({ ...(await original<object>()), useRouter: () => router }));
vi.mock('@/api/businessPurchasing');
const access = vi.hoisted(() => ({ codes: [] as string[] }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    identityGeneration: 1,
    user: { is_superuser: false },
    hasPermission: (code: string) => access.codes.some(name => code.endsWith(name))
  })
}));
vi.mock('@/views/workbench/components/line-chart.vue', () => ({ default: { template: '<i />' } }));

const today = '2026-12-30';
const who = (order: string) => ({ order, order_no: order, supplier: 's1', supplier_name: '一号' });
const goods = (order: string, on: string | null, quantity: number, amount: number) => ({
  ...who(order),
  on,
  batch: null,
  quantity,
  amount: String(amount)
});
const bill = (order: string, on: string | null, amount: number, deposit = false) => ({
  ...who(order),
  on,
  deposit,
  amount: String(amount)
});
const summary: BizWorkbench = {
  as_of: today,
  scope: 'OWN',
  sees_supplier: true,
  new_year: '2027-02-06',
  active: 5,
  goods: [
    goods('T1', '2026-12-26', 100, 20_000),
    goods('T2', '2027-01-06', 200, 50_000),
    goods('T2', '2027-02-05', 300, 60_000),
    goods('T3', '2027-02-06', 400, 1_500_000),
    goods('T4', null, 500, 8_000)
  ],
  bills: [
    bill('T1', today, 5_000, true),
    { ...bill('T2', '2027-01-06', 45_000), supplier: 's2', supplier_name: '二号' },
    bill('T4', null, 8_000)
  ],
  money: { payable: '100000', paid: '42000', in_flight: '5000', owing: '58000', unrecorded: 2 },
  waiting: { supplier: 0, contract: 0, signed: 3, review: 0, pay: 1, ship: 4, invoice: 0 },
  payments: { pending: { count: 2, amount: '1300.20' }, approved: { count: 0, amount: '0' } },
  refunds: { count: 1, amount: '300' },
  people: [],
  months: [{ month: '2026-12', amount: '15003.00' }]
};

const links = { RouterLink: { props: ['to'], template: '<a :data-to="JSON.stringify(to)"><slot /></a>' } };
async function open() {
  const wrapper = mount(Workbench, { global: { plugins: [ElementPlus], stubs: links } });
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  access.codes = ['view_bizorder', 'change_bizorder'];
  setActivePinia(createPinia());
});

describe('采购工作台', () => {
  it('五个时间段都算到那天为止，过了交期的也在里面；年初一那天不算年前', () => {
    const rows = periodsOf(summary).map(row => [row.label, row.orders, row.quantity, row.goods, row.bills]);
    expect(rows).toEqual([
      ['过了交期', 1, 100, 20_000, 0],
      ['7 天内', 2, 300, 70_000, 50_000],
      ['15 天内', 2, 300, 70_000, 50_000],
      ['年前', 2, 600, 130_000, 50_000],
      ['全部', 4, 1500, 1_638_000, 58_000]
    ]);
    expect(periodsOf({ ...summary, as_of: '2027-03-10', new_year: '2028-01-26' })[3]).toMatchObject({
      label: '4 月底前',
      until: '2027-04-30'
    });
    expect(periodsOf({ ...summary, as_of: '2026-12-31', new_year: null })[3].until).toBe('2027-01-31');
  });

  it('日子轴：过期的和没定日期的放两边，货和钱用同一把尺子', () => {
    const line = timelineOf(summary);
    expect(line.goods.map(mark => [mark.key, Math.round(mark.height)])).toEqual([
      ['late', 1],
      ['open', 1],
      ['2027-01-06', 3],
      ['2027-02-05', 4],
      ['2027-02-06', 100]
    ]);
    expect(line.bills.find(mark => mark.key === '2027-01-06')!.height).toBeCloseTo(3);
    expect(line.months.map(month => month.label)).toEqual(['2月']);
    expect(line.newYear).toBeGreaterThan(line.goods.find(mark => mark.on === '2027-02-05')!.at!);
    expect(line.newYear).toBeLessThan(line.goods.find(mark => mark.on === '2027-02-06')!.at!);
  });

  it('大数写成万', () => {
    expect([999, 9_999.6, 53_140, 8_726_446.5, 0].map(wan)).toEqual(['999', '10,000', '5.3万', '873万', '0']);
  });

  it('一句话说清楚自己的概况；默认看年前，点别的段日子轴跟着亮', async () => {
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue(summary);
    const wrapper = await open();
    const said = wrapper.find('header p').text().replace(/\s/g, '');
    expect(said).toBe('你手上有5张在办，年前要出2张、数量600，要付5万，1张过了交期');
    const lit = () => wrapper.findAll('.axis .is-goods .is-lit').length;
    expect(lit()).toBe(2);
    const period = (label: string) => wrapper.findAll('.periods button').find(item => item.text().startsWith(label))!;
    await period('7 天内').trigger('click');
    expect(period('7 天内').attributes('aria-pressed')).toBe('true');
    expect(lit()).toBe(1);
    await period('全部').trigger('click');
    expect(lit()).toBe(3);
  });

  it('点供应商、点步骤去看是哪几张；没登记付款的旧合同说明白', async () => {
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue(summary);
    const wrapper = await open();
    expect(wrapper.text()).toContain('2 张旧合同没登记过付款，按还没付算');
    await wrapper.find('button.rank').trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'biz-orders', query: { supplier: 's2', status: 'ACTIVE' } });
    const step = (label: string) => wrapper.findAll('button.step').find(item => item.text().startsWith(label))!;
    expect(step('审核').attributes('disabled')).toBeDefined();
    await step('盖章').trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'biz-orders', query: { stage: 'TO_SIGN' } });
    expect(wrapper.text()).not.toContain('批了等付款');
    expect(wrapper.text()).not.toContain('每人手上');
  });

  it('带团队的多一块每人手上；人多了合成一行', async () => {
    const people = Array.from({ length: 11 }, (_, index) => ({
      id: `e${index}`,
      name: `业务${index}`,
      orders: 1,
      quantity: 10,
      amount: String(100_000 - index)
    }));
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue({ ...summary, scope: 'TEAM', people });
    const wrapper = await open();
    const panel = wrapper.find('section[aria-label="每人手上没出的货款"]');
    expect(panel.findAll('.rank')).toHaveLength(9);
    expect(panel.text()).toContain('其他 3 人');
    await panel.find('.rank').trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'biz-orders', query: { salesperson: 'e0', status: 'ACTIVE' } });
  });

  it('只能登记付款的财务看得到数，点不进订单', async () => {
    access.codes = ['pay_bizpayment'];
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue({ ...summary, scope: 'ALL' });
    const wrapper = await open();
    expect(wrapper.text()).toContain('还欠');
    expect(wrapper.find('button.rank').exists()).toBe(false);
    await wrapper.find('.axis .bar').trigger('click');
    expect(router.push).not.toHaveBeenCalled();
    expect(wrapper.text()).not.toContain('新建订单');
  });

  it('什么都没有的新人，不画空图', async () => {
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue({ ...summary, active: 0, goods: [], bills: [] });
    const wrapper = await open();
    expect(wrapper.text()).toContain('没有要出的货，也没有要付的钱');
  });

  it('加载失败说清楚，能重试', async () => {
    vi.mocked(api.fetchBizWorkbench).mockRejectedValueOnce(new Error('x')).mockResolvedValue(summary);
    const wrapper = await open();
    expect(wrapper.text()).toContain('采购工作台加载失败');
    await wrapper.find('[role="alert"] button').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('卡在哪一步');
  });
});
