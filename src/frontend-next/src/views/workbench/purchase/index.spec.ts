import { RouterLinkStub, flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PurchaseUnstartedTask } from '@/types/purchaseWorkbench';
import PurchaseWorkbench from './index.vue';
import SpendTrend from './modules/spend-trend.vue';
import { orderPage } from './purchase-flow';

const service = vi.hoisted(() => ({ summary: vi.fn(), items: vi.fn(), spend: vi.fn(), unread: vi.fn() }));
vi.mock('@/api/purchaseWorkbench', () => ({
  getPurchaseWorkbench: service.summary,
  getPurchaseWorkbenchItems: service.items,
  getPurchaseWorkbenchSpend: service.spend
}));
vi.mock('@/api/notifications', async importOriginal => ({
  ...(await importOriginal<typeof import('@/api/notifications')>()),
  getNotificationInbox: service.unread
}));

const counts = {
  unstarted: 1,
  shortage: 2,
  near_due: 1,
  due_today: 0,
  overdue: 3,
  late_for_use: null,
  missing_due: 1,
  bom_changed: 0
};
const supplier = (index: number) => ({
  supplier_id: String(index),
  supplier_name: `供应商${index}`,
  supplier_category: '面料',
  amount: String((7 - index) * 1000),
  order_count: 1,
  line_count: 1,
  unpriced_count: 0
});
const chartStub = { name: 'LineChart', props: ['label', 'unit', 'points'], template: '<div role="img" />' };

const wrappers: Array<ReturnType<typeof mount>> = [];
async function render() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/workbench/purchase', component: { template: '<div />' } }]
  });
  await router.push('/workbench/purchase');
  const wrapper = mount(PurchaseWorkbench, {
    global: {
      plugins: [createPinia(), router],
      stubs: {
        AppWindowDialog: { template: '<div role="dialog"><slot /></div>' },
        RouterLink: RouterLinkStub,
        LineChart: chartStub,
        ElPagination: true
      }
    }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return { wrapper, router };
}

beforeEach(() => {
  vi.clearAllMocks();
  service.summary.mockResolvedValue({
    as_of: '2026-11-26',
    counts,
    overdue_suppliers: [
      { supplier_name: '甲厂', count: 2, days: 33 },
      { supplier_name: '乙厂', count: 1, days: 4 }
    ],
    unstarted_tasks: [
      {
        row_key: 'd:1',
        production_task_id: 'task-42',
        task_number: 'SC-42',
        task_products: '折叠椅',
        material_count: 2,
        purchase_group_id: null,
        purchase_days_remaining: -3,
        latest_purchase_date: '2026-11-23',
        order_delivery_date: '2026-12-30'
      }
    ],
    missing_use_date_count: 1,
    availability_reasons: { shortage: '另有 4 项需求量待核对', late_for_use: '缺少排产材料入库日' }
  });
  service.spend.mockImplementation((period: string) =>
    Promise.resolve({
      start_date: period === 'month' ? '2026-11-01' : '2026-01-01',
      end_date: '2026-11-26',
      year: 2026,
      period,
      unknown_date_count: 0,
      currencies: [
        {
          currency: 'CNY',
          amount: period === 'month' ? '21000' : '40000',
          unpriced_count: 1,
          line_count: 6,
          order_count: 3,
          supplier_count: 6,
          suppliers: Array.from({ length: 6 }, (_, i) => supplier(i + 1)),
          trend: Array.from({ length: 12 }, (_, i) => ({
            month: i + 1,
            amount: '1000',
            line_count: 1,
            unpriced_count: 0
          }))
        }
      ]
    })
  );
  service.items.mockResolvedValue({
    data: [{ row_key: 'd:1', production_task_id: 'task-42', task_number: 'SC-42', material_count: 2 }],
    meta: { total: 1, page: 1, page_size: 20, total_pages: 1 }
  });
  service.unread.mockResolvedValue({
    count: 1,
    data: [{ id: 'notice-1', title: '采购确认提醒', created_at: '2026-11-26T00:30:00Z' }]
  });
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
});

describe('采购工作台', () => {
  it('整月未计价的折线留缺口，当前月提示待计价，实际零金额可绘制', () => {
    const trend = [
      { month: 1, amount: '0', line_count: 1, unpriced_count: 0 },
      { month: 2, amount: '0', line_count: 2, unpriced_count: 2 },
      { month: 3, amount: '80', line_count: 2, unpriced_count: 0 },
      { month: 4, amount: '20', line_count: 1, unpriced_count: 0 },
      { month: 5, amount: '0', line_count: 3, unpriced_count: 3 },
      { month: 6, amount: '0', line_count: 0, unpriced_count: 0 }
    ];
    const chart = mount(SpendTrend, {
      props: { trend, asOf: '2026-05-16', divisor: 1, unit: '元' },
      global: { stubs: { LineChart: chartStub } }
    });
    wrappers.push(chart);
    const points = chart.getComponent(chartStub).props('points') as Array<{ value: number | null; note?: string }>;
    expect(points.map(point => point.value)).toEqual([0, null, 80, 20, null]);
    expect(points[4].note).toBe('3 项待计价');
    expect(chart.findAll('.trend-notes dd').map(item => item.text())).toEqual(['3 月 · 80.00 元', '待计价']);
  });

  it('一眼看到先催哪家、先下哪张单；点供应商只看他欠的，点去下单直接新建需求', async () => {
    const { wrapper } = await render();
    expect(wrapper.get('.headline').text().replace(/\s+/g, '')).toBe('有3项材料逾期没到齐，1张任务还没下单');
    expect(wrapper.get('[data-key=overdue]').classes()).toContain('is-late');
    expect(wrapper.get('[data-key=overdue] .wait').text()).toBe('最久晚 33 天');
    expect(wrapper.get('[data-key=due_today]').classes()).toContain('is-idle');
    const chase = wrapper.findAll('.chase .rank');
    expect(chase.map(row => row.get('b').text())).toEqual(['2 项', '1 项']);
    await chase[0].trigger('click');
    await flushPromises();
    expect(service.items).toHaveBeenLastCalledWith('overdue', 1, expect.any(AbortSignal), '甲厂');
    const task = wrapper.get('.priority-row');
    expect(task.get('.date-tag').text()).toBe('晚 3 天');
    expect(task.text()).toContain('2 项物料 · 最晚 11/23 下单 · 交期 12/30');
    expect(task.find('.handle-link').exists()).toBe(false);
  });

  it('去下单：没有采购需求的从任务新建，已有需求的接着办', () => {
    const task = { production_task_id: 'task-42', purchase_group_id: null } as PurchaseUnstartedTask;
    expect(orderPage(task)).toEqual({ name: 'purchase-order-create', query: { production_task_id: 'task-42' } });
    expect(orderPage({ ...task, purchase_group_id: 'g-1' })).toEqual({
      name: 'purchase-group-detail',
      params: { id: 'g-1' }
    });
  });

  it('按岗位范围展示五项待办、真实未读和有数据的走势月份；未知不显示零', async () => {
    const { wrapper, router } = await render();
    const numbers = Object.fromEntries(
      wrapper
        .findAll('.flow-card')
        .map(item => [item.attributes('data-key'), item.get('.figure span').attributes('aria-label')])
    );
    expect(numbers).toEqual({ unstarted: '1', near_due: '1', due_today: '0', overdue: '3' });
    expect(wrapper.get('.follow-row[data-key=shortage] strong').text()).toBe('2');
    expect(wrapper.get('.follow-row[data-key=late_for_use]').attributes('disabled')).toBeDefined();
    expect(wrapper.get('.follow-row[data-key=late_for_use] strong').text()).toBe('—');
    expect(wrapper.text()).toContain('另有 4 项需求量待核对');
    expect(wrapper.get('.reason').text()).toContain('缺少排产');
    expect(wrapper.get('.money-rule').text()).toContain('本岗可见普通采购');
    expect(wrapper.get('[data-period=month] .period-money').text()).toContain('2.10');
    const points = wrapper.getComponent(chartStub).props('points') as Array<{ name: string }>;
    expect(points.map(point => point.name)).toContain('11月');
    expect(points.map(point => point.name)).not.toContain('12月');
    expect(service.unread).toHaveBeenCalledWith(1, expect.any(AbortSignal), true);
    await wrapper.get('.msgrow').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.query.notification).toBe('notice-1');
  });

  it('切换周期、展开供应商，可从未下单任务查看该单所有物料', async () => {
    const { wrapper } = await render();
    expect(wrapper.findAll('.spend-panels .rank')).toHaveLength(5);
    await wrapper.get('.rankfoot button').trigger('click');
    expect(wrapper.findAll('.spend-panels .rank')).toHaveLength(6);
    await wrapper.get('.option-switch [data-value=year]').trigger('click');
    expect(wrapper.get('.option-switch [aria-pressed=true]').text()).toBe('本年');
    expect(wrapper.get('.rankfoot').text()).toContain('4.00');
    expect(wrapper.findAll('.spend-panels .rank')).toHaveLength(5);
    await wrapper.get('.flow-card[data-key=unstarted]').trigger('click');
    await flushPromises();
    expect(service.items).toHaveBeenCalledWith('unstarted', 1, expect.any(AbortSignal), undefined);
    expect(wrapper.get('tbody').text()).toContain('2 项');
    expect(wrapper.getComponent(RouterLinkStub).props('to')).toEqual({
      name: 'purchase-alerts',
      query: { production_task_id: 'task-42', purchase_scope: 'STANDARD' }
    });
  });

  it('未到货行优先进入有权查看的真实采购批次', async () => {
    service.items.mockResolvedValueOnce({
      data: [
        {
          row_key: 'o:5',
          production_task_id: 'task-42',
          task_number: 'SC-42',
          purchase_order_id: 'order-5',
          actions: [{ kind: 'view_order' }],
          ordered_quantity: '10',
          received_quantity: '2',
          unreceived_quantity: '8',
          ordered_root_count: null,
          received_root_count: null,
          unreceived_root_count: null,
          unit: '米'
        }
      ],
      meta: { total: 1 }
    });
    const { wrapper } = await render();
    await wrapper.get('.flow-card[data-key=overdue]').trigger('click');
    await flushPromises();
    expect(wrapper.getComponent(RouterLinkStub).props('to')).toEqual({
      name: 'purchase-order-detail',
      params: { id: 'order-5' }
    });
    expect(wrapper.get('tbody').text()).toContain('尚欠 8 米');
  });

  it('没有采购单查看权限时，到货行回到采购跟踪、缺料行回到采购预警并定位到该行', async () => {
    const row = {
      row_key: 'd:9',
      production_task_id: 'task-42',
      task_number: 'SC-42',
      actions: [],
      required_quantity: null
    };
    service.items.mockResolvedValueOnce({ data: [row], meta: { total: 1 } });
    const { wrapper } = await render();
    await wrapper.get('.follow-row[data-key=shortage]').trigger('click');
    await flushPromises();
    expect(wrapper.getComponent(RouterLinkStub).props('to')).toEqual({
      name: 'purchase-alerts',
      query: { row_key: 'd:9', production_task_id: 'task-42', purchase_scope: 'STANDARD' }
    });
  });

  it('加载失败清楚提示，空采购和空未读均能正常显示', async () => {
    service.summary.mockRejectedValueOnce(new Error('network'));
    service.spend.mockResolvedValue({
      currencies: [],
      start_date: '2026-11-01',
      end_date: '2026-11-26',
      unknown_date_count: 0
    });
    service.unread.mockResolvedValue({ count: 0, data: [] });
    const { wrapper } = await render();
    expect(wrapper.get('[role=alert]').text()).toContain('加载采购工作台失败');
    expect(wrapper.find('.flow-card').exists()).toBe(false);
    await wrapper.get('[role=alert] button').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('本期暂无供应商采购记录');
    expect(wrapper.text()).toContain('暂无未读消息');
    expect(wrapper.get('.period-money').text()).toContain('0.00');
  });

  it('历史采购缺少确认日时显示未知金额，避免把未归期的明细显示为零', async () => {
    service.spend.mockResolvedValue({
      currencies: [],
      start_date: '2026-11-01',
      end_date: '2026-11-26',
      unknown_date_count: 42
    });
    const { wrapper } = await render();
    expect(wrapper.findAll('.period-money').map(item => item.text().replace(/\s/g, ''))).toEqual(['—元', '—元', '—元']);
    expect(wrapper.text()).toContain('42 项采购明细确认日期待核对');
    expect(wrapper.text()).toContain('暂无可归期金额');
    expect(wrapper.find('.rankfoot').exists()).toBe(false);
    expect(wrapper.find('[role=img]').exists()).toBe(false);
  });
});
