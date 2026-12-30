import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import type { BizWorkbench, WorkbenchOrder } from '@/types/businessPurchasing';
import { boardGroups, daysLeft } from './order-board';
import Workbench from './index.vue';

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('vue-router', async original => ({ ...(await original<object>()), useRouter: () => router }));
vi.mock('@/api/businessPurchasing');
vi.mock('@/views/workbench/components/line-chart.vue', () => ({ default: { template: '<i />' } }));

const STEP_KEYS = ['supplier', 'contract', 'signed', 'review', 'pay', 'ship', 'invoice'] as const;
/** 写法：七个字母，d 办完 n 该办 p 一部分 t 没轮到 x 没记录 */
const steps = (text: string, notes: Record<string, string> = {}) =>
  Object.fromEntries(
    STEP_KEYS.map((key, index) => {
      const state = { d: 'done', n: 'now', p: 'part', t: 'todo', x: 'none' }[text[index]];
      return [key, { state, note: notes[key] ?? '', percent: null, late: false }];
    })
  ) as WorkbenchOrder['steps'];
const row = (order_no: string, delivery_on: string | null, look: string, notes = {}): WorkbenchOrder => ({
  id: order_no,
  order_no,
  supplier_name: '一号',
  product_name: '折叠椅',
  quantity: 100,
  delivery_on,
  batch: null,
  batch_count: 0,
  steps: steps(look, notes)
});
const today = '2026-12-29';
const summary: BizWorkbench = {
  as_of: today,
  scope: 'OWN',
  active: { count: 3, amount: '15003.00' },
  orders: [
    row('T1', '2026-12-26', 'ddddnnt', { pay: '付定金' }),
    row('T4', '2026-12-27', 'ddddddn', { invoice: '没收到' }),
    { ...row('T2', '2027-01-05', 'ddddpnt'), batch: 2, batch_count: 3 },
    row('T5', '2027-01-06', 'ddntttt', { signed: '等 12 天' }),
    row('T3', null, 'ddddxnt')
  ],
  payments: { pending: { count: 2, amount: '1300.20' }, approved: { count: 0, amount: '0' } },
  refunds: { count: 1, amount: '300' },
  months: [{ month: '2026-12', amount: '15003.00' }],
  suppliers: [{ supplier: 's1', name: '一号工厂有限公司', amount: '15003.00', orders: 3 }]
};

const links = { RouterLink: { props: ['to'], template: '<a :data-to="JSON.stringify(to)"><slot /></a>' } };
async function open() {
  const wrapper = mount(Workbench, { global: { plugins: [ElementPlus], stubs: links } });
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  setActivePinia(createPinia());
});

describe('采购工作台', () => {
  it('按离交期几天分段，边上那天算进前一段；合同没办好的在最前，出完的在最后', () => {
    const days = ['2026-12-28', '2026-12-29', '2027-01-05', '2027-01-06', '2027-01-13', '2027-01-28', '2027-01-29'];
    const groups = boardGroups([...days.map(on => row(on, on, 'ddddnnt')), row('x', null, 'ddddnnt')], today);
    expect(groups.map(group => [group.key, group.rows.length])).toEqual([
      ['late', 1],
      ['week', 2],
      ['fortnight', 2],
      ['month', 1],
      ['later', 1],
      ['open', 1]
    ]);
    expect(boardGroups(summary.orders, today).map(group => group.key)).toEqual([
      'paper',
      'late',
      'week',
      'open',
      'shipped'
    ]);
    expect([-3, 0, 5, null].map(daysLeft)).toEqual(['过 3 天', '今天', '还有 5 天', '']);
  });

  it('一张一行，表头写每一步卡着几张，点了只看这些，再点回来', async () => {
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue(summary);
    const wrapper = await open();
    const head = (label: string) => wrapper.findAll('thead button').find(item => item.text().startsWith(label))!;
    const numbers = () => wrapper.findAll('tr.order a').map(item => item.text());
    expect(['选供应商', '盖章', '付款', '出货', '收票'].map(label => head(label).find('b').text())).toEqual([
      '0',
      '1',
      '1',
      '3',
      '1'
    ]);
    expect(head('选供应商').attributes('disabled')).toBeDefined();
    expect(numbers()).toEqual(['T5', 'T1', 'T2', 'T3', 'T4']);
    expect(wrapper.text()).toContain('第 2 批，共 3 批');
    await head('盖章').trigger('click');
    expect(numbers()).toEqual(['T5']);
    expect(wrapper.text()).toContain('等 12 天');
    await head('盖章').trigger('click');
    expect(numbers()).toHaveLength(5);
    await wrapper.find('tr.order').trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'biz-order-detail', params: { orderId: 'T5' } });
  });

  it('等着办的钱有才写；签约金额里点供应商看他家的订单', async () => {
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue(summary);
    const wrapper = await open();
    expect(wrapper.find('header').text()).toContain('付款等审批 2 笔，1,300.20');
    expect(wrapper.find('header').text()).not.toContain('批了等付款');
    expect(wrapper.text()).toContain('只算你经手的订单');
    await wrapper.find('[data-value="spend"]').trigger('click');
    await wrapper.find('button.rank').trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'biz-orders', query: { supplier: 's1' } });
  });

  it('加载失败说清楚，能重试', async () => {
    vi.mocked(api.fetchBizWorkbench).mockRejectedValueOnce(new Error('x')).mockResolvedValue(summary);
    const wrapper = await open();
    expect(wrapper.text()).toContain('采购工作台加载失败');
    await wrapper.find('[role="alert"] button').trigger('click');
    await flushPromises();
    expect(wrapper.findAll('tr.order')).toHaveLength(5);
  });
});
