import { RouterLinkStub, enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuthStore } from '@/stores/auth';
import type { MerchandiserActivity, MerchandiserItems, MerchandiserOverview } from '@/types/merchandiserWorkbench';
import MerchandiserWorkbench from './index.vue';

const api = vi.hoisted(() => ({ overview: vi.fn(), activity: vi.fn(), items: vi.fn(), inbox: vi.fn() }));
vi.mock('@/api/merchandiserWorkbench', () => ({
  getMerchandiserOverview: api.overview,
  getMerchandiserActivity: api.activity,
  getMerchandiserItems: api.items
}));
vi.mock('@/api/notifications', async original => ({
  ...(await original<typeof import('@/api/notifications')>()),
  getNotificationInbox: api.inbox
}));
enableAutoUnmount(afterEach);

const overview: MerchandiserOverview = {
  as_of: '2026-11-26',
  counts: { need: 5, soon: 4, late: 3, owing: 2, past: 1, unsent: 3, returns: 1, ordinary: 1 },
  past_tasks: [
    {
      task_id: 'task-9',
      task_number: 'SC-9',
      products: '折叠椅',
      status: '生产中',
      delivery_date: '2026-11-16',
      days_to_due: -10,
      count: null
    }
  ],
  need_tasks: [
    {
      task_id: 'task-8',
      task_number: 'SC-8',
      products: '沙滩椅',
      status: '生产中',
      delivery_date: '2026-11-30',
      days_to_due: 4,
      count: 5
    }
  ],
  upcoming: ['11-26', '11-27', '11-28', '11-29', '11-30', '12-01', '12-02'].map((day, i) => ({
    date: `2026-${day}`,
    count: i - 2 > 0 ? 1 : 0
  }))
};
const activity: MerchandiserActivity = {
  start_date: '2026-11-01',
  end_date: '2026-11-30',
  as_of: '2026-11-26',
  task_count: 5,
  purchase_order_count: 4,
  supplier_count: 2,
  amounts: [
    { currency: 'CNY', amount: '1234.50' },
    { currency: 'USD', amount: '1200' }
  ],
  unpriced_count: 1,
  undated_count: 2,
  unknown_supplier_count: 0,
  suppliers: [
    { id: 's1', name: '纸箱厂', order_count: 3, unpriced_count: 1, amounts: [{ currency: 'CNY', amount: '1234.50' }] },
    { id: 's2', name: '吊牌厂', order_count: 1, unpriced_count: 0, amounts: [{ currency: 'USD', amount: '1200' }] }
  ]
};
const items: MerchandiserItems = {
  data: {
    columns: [
      { key: 'supplier', label: '丝印厂' },
      { key: 'due', label: '丝印厂待交' }
    ],
    rows: [{ task_id: 'task-1', task_number: 'SC-11', cells: { supplier: '丝印一厂', due: '70 片' } }]
  },
  meta: { page: 1, page_size: 20, total: 1, total_pages: 1 }
};
async function render(superuser = false) {
  const pinia = createPinia();
  if (superuser) useAuthStore(pinia).user = { is_superuser: true, permissions: [] } as never;
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div />' } }]
  });
  await router.push('/');
  const page = mount(MerchandiserWorkbench, {
    global: {
      plugins: [pinia, router],
      stubs: {
        AppWindowDialog: { template: '<div role="dialog"><slot /></div>' },
        RouterLink: RouterLinkStub,
        ElPagination: true
      }
    }
  });
  await flushPromises();
  return { page, auth: useAuthStore(pinia) };
}
beforeEach(() => {
  vi.resetAllMocks();
  api.overview.mockResolvedValue(overview);
  api.activity.mockResolvedValue(activity);
  api.items.mockResolvedValue(items);
  api.inbox.mockResolvedValue({
    count: 1,
    data: [{ id: 'n1', title: '包材 BOM 已确认', created_at: '2026-11-26T00:00:00Z' }]
  });
});

describe('跟单工作台', () => {
  it('首屏保留五项待办和未读消息，点丝印待交先看真实单号，再进生产任务', async () => {
    const { page } = await render();
    expect(page.text()).toContain('本人跟进的生产任务');
    const numbers = Object.fromEntries(
      page
        .findAll('.flow-card')
        .map(node => [node.attributes('data-key'), node.get('.figure span').attributes('aria-label')])
    );
    expect(numbers).toEqual({
      past: '1',
      ordinary: '1',
      returns: '1',
      need: '5',
      soon: '4',
      late: '3',
      unsent: '3',
      owing: '2'
    });
    expect(page.find('table').exists()).toBe(false);
    expect(page.get('.msgrow').text()).toContain('包材 BOM 已确认');
    await page.get('.flow-card[data-key=owing]').trigger('click');
    await flushPromises();
    expect(api.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ category: 'owing' }),
      1,
      expect.any(AbortSignal)
    );
    expect(page.get('th').text()).toBe('生产任务单号');
    expect(page.get('tbody').text()).toContain('70 片');
    expect(page.getComponent('.item-link').getComponent(RouterLinkStub).props('to')).toEqual({
      name: 'production-task-detail',
      params: { taskId: 'task-1' }
    });
  });
  it('一眼看到先跟哪几张、先买谁的包材，可以直接去办；没有包材采购权限时不给下单入口', async () => {
    const { page } = await render(true);
    expect(page.get('.headline').text().replace(/\s+/g, '')).toBe('1张任务已过交期，5项包材还没买齐');
    const past = page.get('.past-tasks .priority-row');
    expect(past.get('.date-tag').text()).toBe('晚 10 天');
    expect(past.text()).toContain('生产中 · 交期 11/16');
    const need = page.get('.need-tasks .priority-row');
    expect(need.text()).toContain('5 项包材没买齐 · 交期 11/30');
    expect(need.getComponent(RouterLinkStub).props('to')).toEqual({
      name: 'packaging-purchase-create',
      query: { production_task_id: 'task-8' }
    });
    const limited = await render();
    expect(limited.page.find('.need-tasks .handle-link').exists()).toBe(false);
  });
  it('管理员没有跟单任务时写明看的是全部；七天都没有交期就不画图', async () => {
    api.overview.mockResolvedValue({
      ...overview,
      scope: 'ALL',
      upcoming: overview.upcoming.map(day => ({ ...day, count: 0 }))
    });
    const { page } = await render();
    expect(page.text()).toContain('全部生产任务');
    expect(page.find('.week-trend').exists()).toBe(false);
    expect(page.text()).toContain('未来七天没有到交期的任务');
  });
  it('点交期仅查当天，切季度后按新的周期查任务、已确认采购与供应商明细', async () => {
    const { page } = await render();
    expect(page.findAll('.week-trend button')).toHaveLength(7);
    await page.findAll('.week-trend button')[1].trigger('click');
    await flushPromises();
    expect(api.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ category: 'day', date: '2026-11-27' }),
      1,
      expect.any(AbortSignal)
    );
    await page.get('.option-switch [data-value=quarter]').trigger('click');
    await flushPromises();
    expect(api.activity).toHaveBeenLastCalledWith('quarter', expect.any(AbortSignal));
    for (const [i, category] of ['period_tasks', 'period_purchases'].entries()) {
      await page.findAll('.metric')[i].trigger('click');
      await flushPromises();
      expect(api.items).toHaveBeenLastCalledWith(
        expect.objectContaining({ category, period: 'quarter' }),
        1,
        expect.any(AbortSignal)
      );
    }
    await page.findAll('.metric')[2].trigger('click');
    await page.findAll('.directory button')[1].trigger('click');
    await flushPromises();
    expect(api.items).toHaveBeenLastCalledWith(
      expect.objectContaining({ category: 'supplier', period: 'quarter', supplier_id: 's2' }),
      1,
      expect.any(AbortSignal)
    );
  });
  it('采购额和供应商排名按币种展示，待计价及缺日期可见', async () => {
    const { page } = await render();
    expect(page.findAll('.quantities strong').map(n => n.text())).toEqual(['¥1,234.5', '1,200 USD']);
    expect(
      page
        .findAll('.missing')
        .map(node => node.text())
        .join()
    ).toContain('1 行待计价');
    expect(
      page
        .findAll('.missing')
        .map(node => node.text())
        .join()
    ).toContain('2 行缺确认日期');
    expect(page.findAll('.rank')).toHaveLength(1);
    expect(page.get('.rank').text()).toContain('纸箱厂');
    await page.get('.factory-panel .option-switch [data-value=USD]').trigger('click');
    expect(page.get('.rank').text()).toContain('吊牌厂');
    expect(page.get('.factory-panel .totals b').text()).toBe('1 家 · 1,200 USD');
  });
  it('无查看权限与零分开；失败可重试，切换身份会关闭前一账号的明细', async () => {
    api.overview
      .mockRejectedValueOnce(new Error('network'))
      .mockResolvedValueOnce({ ...overview, counts: { ...overview.counts, late: null, unsent: null, past: 0 } });
    api.activity.mockResolvedValueOnce({
      ...activity,
      amounts: [],
      suppliers: [],
      supplier_count: null,
      purchase_order_count: null,
      unpriced_count: 0,
      undated_count: 0
    });
    api.items.mockResolvedValueOnce({ ...items, data: { columns: [], rows: [] } });
    const { page, auth } = await render();
    expect(page.get('[role=alert]').text()).toContain('加载跟单工作台失败');
    await page.get('[role=alert] button').trigger('click');
    await flushPromises();
    expect(page.get('.flow-card[data-key=late]').attributes('disabled')).toBeDefined();
    expect(page.get('.flow-card[data-key=past]').classes()).toContain('is-idle');
    expect(page.get('.factory-panel .section-state').text()).toBe('无查看权限');
    await page.get('.flow-card[data-key=past]').trigger('click');
    await flushPromises();
    expect(page.get('[role=dialog]').text()).toContain('当前没有符合条件的记录');
    auth.identityGeneration += 1;
    await flushPromises();
    expect(page.find('[role=dialog]').exists()).toBe(false);
    expect(api.inbox).toHaveBeenCalledTimes(2);
    expect(page.get('.flow-card[data-key=late] .figure span').attributes('aria-label')).toBe('3');
  });
});
