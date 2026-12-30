import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import { daysLeft, deliveryColumns } from './delivery-columns';
import Workbench from './index.vue';

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('vue-router', async original => ({ ...(await original<object>()), useRouter: () => router }));
vi.mock('@/api/businessPurchasing');
vi.mock('@/views/workbench/components/line-chart.vue', () => ({ default: { template: '<i />' } }));

const row = (order_no: string, delivery_on: string | null = null) => ({
  id: order_no,
  order_no,
  supplier_name: '一号',
  product_name: '折叠椅',
  quantity: 100,
  delivery_on,
  batch: null,
  batch_count: 0
});
const today = '2026-12-29';
const summary = {
  as_of: today,
  own_only: true,
  active: { count: 3, amount: '15003.00' },
  deliveries: [row('T1', '2026-12-26'), { ...row('T2', '2027-01-05'), batch: 2, batch_count: 3 }, row('T3')],
  changed: { count: 0, rows: [] },
  no_supplier: { count: 1, rows: [{ ...row('T5'), days: 0 }] },
  unsigned: { count: 1, rows: [{ ...row('T1'), days: 12, note: '' }] },
  reviewing: { count: 0, rows: [] },
  drafts: { count: 1, rows: [{ ...row(''), id: 'd1', updated_at: '2026-12-28T02:00:00Z' }] },
  payments: { pending: { count: 2, amount: '1300.20' }, approved: { count: 0, amount: '0' } },
  uninvoiced: { count: 1, rows: [{ ...row('T5'), days: 4 }] },
  refunds: { count: 1, rows: [{ ...row('YP1'), id: 'y1', amount: '300' }] },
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
  it('按离交期几天分列，边上那天算进前一列', () => {
    const rows = ['2026-12-28', '2026-12-29', '2027-01-05', '2027-01-06', '2027-01-13', '2027-01-28', '2027-01-29'];
    const columns = deliveryColumns([...rows.map(on => row(on, on)), row('x')], today);
    expect(columns.map(column => column.rows.length)).toEqual([1, 2, 2, 1, 1, 1]);
    expect([-3, 0, 5, null].map(daysLeft)).toEqual(['过 3 天', '今天', '5 天', '']);
  });

  it('订单落在对的列里，草稿点进去是编辑，供应商点进去是他家的订单', async () => {
    vi.mocked(api.fetchBizWorkbench).mockResolvedValue(summary);
    const wrapper = await open();
    const column = (name: string) => wrapper.find(`section[aria-label="${name}"]`).text();
    expect(column('过了交期')).toContain('过 3 天');
    expect(column('7 天内')).toContain('2/3 批');
    expect(column('还没起算')).toContain('T3');
    expect(column('待盖章')).toContain('等了 12 天');
    expect(column('付款')).toContain('1,300.20');
    expect(column('出了货，票没收齐')).toContain('出货 4 天');
    expect(wrapper.find('section[aria-label="样品费该退"] li a').attributes('data-to')).toContain('"sample":"y1"');
    expect(wrapper.text()).toContain('只算你经手的订单');
    await wrapper.find('button.rank').trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'biz-orders', query: { supplier: 's1' } });
  });

  it('加载失败说清楚，能重试', async () => {
    vi.mocked(api.fetchBizWorkbench).mockRejectedValueOnce(new Error('x')).mockResolvedValue(summary);
    const wrapper = await open();
    expect(wrapper.text()).toContain('采购工作台加载失败');
    await wrapper.find('[role="alert"] button').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('离交期还有几天');
  });
});
