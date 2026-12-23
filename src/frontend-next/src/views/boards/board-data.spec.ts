import { defineComponent, h } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type {
  BoardSection,
  ProductionBoardOrder,
  ProductionBoardPayload,
  WarehouseBoardMovements,
  WarehouseBoardPayload
} from '@/types/boards';
import { noReports, orderRows, orderScope, productionMetrics, taskRows } from './production-view';
import { useBoard } from './use-board';
import { movementRows, warehouseMetrics } from './warehouse-view';

const ready = <T>(data: T): BoardSection<T> => ({ state: 'READY', reason: '', data });
const forbidden: BoardSection<never> = { state: 'FORBIDDEN', reason: '', data: null };

const order = (change: Partial<ProductionBoardOrder>): ProductionBoardOrder => ({
  id: '1',
  task_number: 'T-1',
  product: '折叠椅',
  product_count: 1,
  product_number: '',
  specification: '',
  quantity: 100,
  unit: '张',
  priority: 'NORMAL',
  priority_display: '普通',
  status: 'IN_PRODUCTION',
  status_display: '生产中',
  delivery_date: '2026-12-30',
  days_to_due: 7,
  scheduled: true,
  stages: [],
  ...change
});
const stage = {
  key: 'METAL',
  label: '金工',
  state: 'WAITING',
  percent: 0,
  note: '0%',
  due_date: '2026-12-20',
  overdue: true
} as const;
const orders = {
  counts: { waiting: 1, working: 3, paused: 0, completed_today: 0, due_soon: 1, overdue: 2 },
  total: 3,
  schedules_readable: true,
  items: [
    order({
      stages: [
        { ...stage, due_date: '2026-12-22' },
        { ...stage, key: 'CUTTING', label: '裁剪', state: 'DONE', percent: null, due_date: null, overdue: false },
        { ...stage, key: 'RECEIPT', label: '入库', due_date: null, overdue: false }
      ]
    }),
    order({
      id: '2',
      task_number: 'T-2',
      product_count: 3,
      quantity: null,
      unit: '',
      stages: [{ ...stage, state: 'UNKNOWN', percent: null, note: '暂无有效工价' }]
    }),
    order({ id: '3', task_number: 'T-3', scheduled: false })
  ]
};
const production: ProductionBoardPayload = {
  today: '2026-12-23',
  orders: ready(orders),
  reports: ready({ today: 0, yesterday: 0, latest_date: '2026-11-26', daily: [], employees: [], recent: [] }),
  quality: forbidden
};

describe('生产看板的数据换算', () => {
  it('没有权限的指标留空，有权限的照实显示 0', () => {
    const values = Object.fromEntries(productionMetrics(production).map(item => [item.label, item.value]));
    expect(values).toMatchObject({
      今日报工数: 0,
      逾期工单数: 2,
      逾期工序数: 2,
      今日外发不良数: null,
      今日外发不良率: null
    });
    expect(productionMetrics(undefined).every(item => item.value === null)).toBe(true);
  });

  it('今天没有检验时不写不良率', () => {
    const day = { date: '2026-12-23', checked: 0, defective: 0 };
    const quality = ready({
      pending: 2,
      today: day,
      yesterday: { ...day, checked: 50, defective: 1 },
      daily: [],
      reasons: [],
      recent: []
    });
    const [count, rate] = productionMetrics({ ...production, quality }).slice(4, 6);
    expect(count).toMatchObject({ value: 0, comparison: { text: '1', direction: 'down', good: true } });
    expect(rate).toMatchObject({ value: null, comparison: undefined });
  });

  it('不同单位不相加，多款工单写明款数，没排产的说明原因', () => {
    const rows = orderRows(orders);
    expect(rows.map(row => [row.product, row.planned, row.processes.length, row.status])).toEqual([
      ['折叠椅', '100 张', 3, '没有厂内工序'],
      ['折叠椅 等 3 款', '—', 1, '没有厂内工序'],
      ['折叠椅', '100 张', 0, '还没排产']
    ]);
    expect(rows[0]!.processes.map(row => [row.state, row.percent, row.note])).toEqual([
      ['waiting', 0, '12-22 已逾期'],
      ['done', 100, '已完成'],
      ['waiting', 0, '']
    ]);
  });

  it('无权查看排产时不写成“还没排产”，工单太多时写明只显示一部分', () => {
    const hidden = { ...orders, schedules_readable: false, total: 200, items: [order({ scheduled: false })] };
    expect(orderRows(hidden)[0]!.status).toBe('无权查看排产');
    const metric = productionMetrics({ ...production, orders: ready(hidden) }).find(
      item => item.label === '逾期工序数'
    );
    expect(metric!.value).toBeNull();
    expect(orderScope(hidden)).toBe('交期最早的 1 单，共 200 单');
    expect(orderScope(orders)).toBeUndefined();
  });

  it('任务进度只列没做完的厂内工序，计划早的在前', () => {
    expect(taskRows(orders, production.today).map(row => [row.order, row.process, row.percent, row.late])).toEqual([
      ['T-2', '金工', '暂无有效工价', '逾期 3 天'],
      ['T-1', '金工', '0%', '逾期 1 天']
    ]);
  });

  it('没有报工时写明最近一次的日期', () => {
    expect(noReports(production.reports.data, '今日')).toBe('今日暂无报工，最近一次是 11-26');
    expect(noReports(null, '本月')).toBe('本月暂无报工');
  });
});

describe('仓库看板的数据换算', () => {
  const movement = (id: string, direction: 'IN' | 'OUT', date: string) => ({
    id,
    direction,
    date,
    occurred_at: `${date}T02:00:00Z`,
    type: '采购入库',
    number: id,
    name: '铁管',
    specification: '',
    warehouse: '原料仓',
    quantity: 5,
    unit: '根'
  });
  const movements = (change: Partial<WarehouseBoardMovements>) =>
    ready<WarehouseBoardMovements>({ today: 0, today_kinds: {}, daily: [], ranking: [], recent: [], ...change });
  const payload: WarehouseBoardPayload = {
    today: '2026-12-23',
    queues: { purchase: 2, issue: null, quality: 0 },
    stock: ready({ raw_count: 40, semi_count: 9, ages: [], items: [] }),
    inbound: movements({
      today: 3,
      today_kinds: { MATERIAL_INBOUND: 2, TUBE_OUTSOURCING_RETURN: 1 },
      recent: [movement('IN-1', 'IN', '2026-12-18')]
    }),
    outbound: forbidden
  };

  it('按种数和笔数统计，没有权限的留空', () => {
    const values = Object.fromEntries(warehouseMetrics(payload).map(item => [item.label, item.value]));
    expect(values).toEqual({
      在库材料种数: 49,
      待收货单数: 2,
      待发料任务数: null,
      今日入库笔数: 3,
      今日采购入库: 2,
      今日采购退货: null,
      今日出库笔数: null,
      今日车间领料: null,
      外发待质检单数: 0
    });
  });

  it('流水按日期倒序，数量带方向和单位；只能看入库时也能显示', () => {
    expect(movementRows(payload).map(row => row.quantity)).toEqual(['+5 根']);
    const outbound = movements({
      recent: [movement('OUT-1', 'OUT', '2026-12-20'), movement('OUT-2', 'OUT', '2026-12-01')]
    });
    expect(movementRows({ ...payload, outbound }).map(row => [row.number, row.quantity])).toEqual([
      ['OUT-1', '−5 根'],
      ['IN-1', '+5 根'],
      ['OUT-2', '−5 根']
    ]);
  });
});

describe('看板定时更新', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  interface Payload {
    today: string;
    reports: BoardSection<{ today: number }>;
  }
  function open(load: (signal: AbortSignal) => Promise<Payload>) {
    let board!: ReturnType<typeof useBoard<Payload>>;
    const wrapper = mount(
      defineComponent(() => {
        board = useBoard(load);
        return () => h('i');
      })
    );
    return { board, wrapper };
  }
  const payload = (today: number): Payload => ({ today: '2026-12-23', reports: ready({ today }) });

  it('每分钟读取一次；内容没变时沿用原对象，离开后停止', async () => {
    const load = vi.fn(async () => payload(5));
    const { board, wrapper } = open(load);
    expect(board.blocked(undefined, '报工')).toBe('正在读取…');
    await flushPromises();
    const before = board.data.value!.reports;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(load).toHaveBeenCalledTimes(2);
    expect(board.data.value!.reports).toBe(before);
    load.mockResolvedValue(payload(6));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(board.data.value!.reports.data!.today).toBe(6);
    wrapper.unmount();
    await vi.advanceTimersByTimeAsync(180_000);
    expect(load).toHaveBeenCalledTimes(3);
  });

  it('更新失败时保留上次的数据并说明，之后自动恢复', async () => {
    const load = vi.fn(async () => payload(5));
    const { board, wrapper } = open(load);
    await flushPromises();
    load.mockRejectedValueOnce(new AxiosError('Network Error'));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(board.data.value!.reports.data!.today).toBe(5);
    expect(board.status.value.error).toContain('网络连接异常');
    await vi.advanceTimersByTimeAsync(60_000);
    expect(board.status.value.error).toBe('');
    expect(board.blocked(forbidden, '报工')).toBe('当前账号没有查看报工的权限');
    wrapper.unmount();
  });

  it('页面在后台时不请求，切回来立即补上', async () => {
    const load = vi.fn(async () => payload(5));
    const { wrapper } = open(load);
    await flushPromises();
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    await vi.advanceTimersByTimeAsync(300_000);
    expect(load).toHaveBeenCalledTimes(1);
    hidden.mockReturnValue(false);
    document.dispatchEvent(new Event('visibilitychange'));
    await flushPromises();
    expect(load).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });
});
