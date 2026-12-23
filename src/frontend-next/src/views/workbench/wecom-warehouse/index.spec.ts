import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { RouterView, createMemoryHistory, createRouter } from 'vue-router';
import { createPinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { workbenchRoutes } from '@/router/modules/workbench';
import { useAuthStore } from '@/stores/auth';
import type {
  WarehouseActivity,
  WarehouseCard,
  WarehouseDetail,
  WarehouseOverview,
  WarehouseRow
} from '@/types/warehouseWorkbench';

const api = vi.hoisted(() => ({ overview: vi.fn(), items: vi.fn(), detail: vi.fn(), activity: vi.fn() }));
vi.mock('@/api/warehouseWorkbench', () => ({
  getWarehouseOverview: api.overview,
  getWarehouseItems: api.items,
  getWarehouseDetail: api.detail,
  getWarehouseActivity: api.activity
}));
enableAutoUnmount(afterEach);
const task: WarehouseRow = {
  id: 'task-1',
  kind: 'task',
  task_number: 'SC-2601',
  product: '折叠椅',
  number: '',
  party: '金工车间',
  date: '2026-11-25',
  status: '待仓库审核',
  document_count: 2
};
const issue: WarehouseRow = { ...task, id: 'issue-1', kind: 'issue', number: 'LL260101' };
const order: WarehouseRow = {
  ...task,
  id: 'out-7',
  kind: 'outsourcing',
  number: 'WF261103003',
  party: '车缝厂',
  status: '部分回货'
};
const rowMeta = (total: number) => ({ total, page_size: 20, total_pages: Math.ceil(total / 20), page: 1 });
const card = (
  count: number,
  preview: WarehouseRow | null,
  breakdown: WarehouseCard['breakdown'] = {}
): WarehouseCard => ({ count, preview, breakdown, available: true });
const overview: WarehouseOverview = {
  as_of: '2026-11-26',
  queues: {
    inbound: card(1, null, { semi: 0, finished: 1 }),
    purchase: card(0, null, { partial: 0 }),
    issue: card(1, task, { documents: 2 }),
    dispatch: card(1, order, { partial: 1 }),
    returns: card(1, order, { overdue: 1, today: 0 })
  },
  priority: [{ ...order, queue: 'returns' }]
};
const activity: WarehouseActivity = {
  start_date: '2026-11-01',
  end_date: overview.as_of,
  counts: { inbound: 1, purchase: 3, issue: 0, dispatch: 1, returns: 2 },
  records: []
};
const returnDetail: WarehouseDetail = {
  row: order,
  lines: [{ name: '椅座面', unit: '件', required: '600', done: '260', remaining: '340', basis_label: '整单部位需求' }],
  movements: [
    { date: '2026-11-25', action: '仓库收回', number: 'RK002', description: '椅座面 260 件' },
    { date: '2026-11-22', action: '仓库发出', number: 'CK001', description: '座面上片 400 片' }
  ],
  related: { queue: 'dispatch', id: order.id, kind: order.kind }
};

beforeEach(() => {
  vi.resetAllMocks();
  api.overview.mockResolvedValue(overview);
  api.items.mockResolvedValue({ data: [issue], meta: rowMeta(1) });
  api.detail.mockResolvedValue(returnDetail);
  api.activity.mockResolvedValue({ data: activity, meta: rowMeta(0) });
});
describe('企微仓库待办', () => {
  async function openCard() {
    const routes = workbenchRoutes.filter(route => route.name === 'warehouse-webview');
    const router = createRouter({ history: createMemoryHistory(), routes });
    await router.push('/wecom/workbench/warehouse');
    const pinia = createPinia();
    useAuthStore(pinia).applyAuthResponse({
      authenticated: true,
      user: {
        id: 123,
        username: 'warehouse',
        display_name: '仓管',
        is_superuser: false,
        employee: { id: 'e1', employee_code: 'E1', display_name: '仓管', status: 'ACTIVE' },
        permissions: [],
        data_scope: 'SELF'
      }
    });
    localStorage.removeItem('haiqu.wecom.workbench.v1');
    const page = mount(RouterView, {
      global: { plugins: [pinia, router], stubs: { teleport: true, ElPagination: true } }
    });
    await vi.waitFor(() => expect(page.find('.metrics').exists()).toBe(true));
    await flushPromises();
    return { page, router };
  }

  it('显示三项原始数量，优先单可直接进入原单，发料任务可继续打开领料单', async () => {
    const { page, router } = await openCard();
    expect(page.findAll('.metrics strong').map(el => el.text())).toEqual(['0', '1', '1']);
    expect(page.get('.priority').text()).toContain('椅座面 · 尚待回仓 340 件');
    const issueUrl = page.get('[data-queue=issue]').attributes('href')!;
    await router.push(page.get('.priority').attributes('href')!);
    await flushPromises();
    expect(page.find('.warehouse-webview-card').exists()).toBe(false);
    expect(api.detail).toHaveBeenLastCalledWith(
      { queue: 'returns', kind: order.kind, id: order.id },
      expect.any(AbortSignal)
    );
    expect(page.get('.webview-title').text()).toBe('外发待收回明细');
    api.items.mockResolvedValueOnce({ data: [task], meta: rowMeta(1) });
    await router.push(issueUrl);
    await flushPromises();
    await page.get('.webview-record').trigger('click');
    await flushPromises();
    expect(api.items).toHaveBeenLastCalledWith('issue', task.id, 1, expect.any(AbortSignal));
    await page.get('.webview-record').trigger('click');
    await flushPromises();
    expect(api.detail).toHaveBeenLastCalledWith(
      { queue: 'issue', kind: 'issue', id: issue.id },
      expect.any(AbortSignal)
    );
    expect(api.overview).toHaveBeenCalledTimes(1);
  });

  it('同单有多个到货日，只提示优先日期仍有欠数的物料', async () => {
    const purchase = { ...issue, queue: 'purchase', kind: 'purchase', number: 'CG-1', date: '2026-11-25' };
    api.overview.mockResolvedValue({ ...overview, priority: [purchase] });
    api.detail.mockResolvedValue({
      ...returnDetail,
      row: purchase,
      lines: [
        { name: '下周到货的管材', date: '2026-12-02', unit: '根', remaining: '30' },
        { name: '已到齐的管材', date: purchase.date, unit: '根', remaining: '0' },
        { name: '椅架管', date: purchase.date, unit: '根', remaining: '5' }
      ]
    });
    const { page } = await openCard();
    expect(page.get('.priority strong').text()).toBe('椅架管 · 待收货 5 根');
  });

  it('企微以编码后的本应用地址打开清单，空待办与无权查看分别展示', async () => {
    const ua = vi.spyOn(window.navigator, 'userAgent', 'get').mockReturnValue('wxwork/4.1');
    try {
      api.overview.mockResolvedValue({
        ...overview,
        priority: [],
        queues: { ...overview.queues, inbound: { available: false, count: null, breakdown: {}, preview: null } }
      });
      const { page } = await openCard();
      expect(page.get('[data-queue=purchase]').attributes('href')).toBe(
        `wxwork://openurl?url=${encodeURIComponent(`${location.origin}/wecom/workbench/warehouse/purchase`)}`
      );
      expect(page.get('[data-queue=purchase] strong').text()).toBe('0');
      expect(page.get('[data-queue=inbound]').attributes('href')).toBeUndefined();
      expect(page.get('[data-queue=inbound]').text()).toContain('无查看权限');
      expect(page.get('.no-priority').text()).toContain('暂无');
      expect(api.detail).not.toHaveBeenCalled();
    } finally {
      ua.mockRestore();
    }
  });
});
