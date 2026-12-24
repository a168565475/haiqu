import { describe, expect, it } from 'vitest';
import type { BoardStage, ProductionBoardOrder, ProductionBoardOrders } from '@/types/boards';
import { openOrders, processPressure, stuckAt } from './order-pressure';

const labels: Record<string, string> = { METAL: '金工', CUTTING: '裁剪', ASSEMBLY: '装配', RECEIPT: '入库' };
const stage = (key: string, state: BoardStage['state'], overdue = false): BoardStage => ({
  key,
  label: labels[key]!,
  state,
  percent: null,
  note: '',
  due_date: null,
  overdue
});
const order = (value: Partial<ProductionBoardOrder>) =>
  ({ scheduled: true, stages: [], ...value }) as ProductionBoardOrder;

describe('各工序压力', () => {
  it('做完的工序不算；排了没做完的按计划日期、没排产的按交期算过没过', () => {
    const orders = {
      counts: { waiting: 2, working: 2, paused: 1, completed_today: 4, due_soon: 0, overdue: 1 },
      items: [
        order({ stages: [stage('METAL', 'DONE'), stage('CUTTING', 'WAITING', true), stage('RECEIPT', 'WAITING')] }),
        order({ stages: [stage('METAL', 'UNKNOWN'), stage('CUTTING', 'WORKING')] }),
        order({ scheduled: false, days_to_due: -3 }),
        order({ scheduled: false, days_to_due: null })
      ],
      total: 4,
      schedules_readable: true
    } as ProductionBoardOrders;
    const rows = Object.fromEntries(processPressure(orders).map(row => [row.name, [row.total, row.late]]));
    expect(rows).toEqual({ 金工: [1, 0], 裁剪: [2, 1], 车缝: [0, 0], 装配: [0, 0], 还没排产: [2, 1] });
    expect(openOrders(orders)).toBe(5);
  });

  it('卡在第一道没做完的工序；工序都做完了是等入库', () => {
    expect(stuckAt(order({ scheduled: false }))).toBe('还没排产');
    expect(
      stuckAt(order({ stages: [stage('METAL', 'DONE'), stage('ASSEMBLY', 'DONE'), stage('CUTTING', 'WAITING')] }))
    ).toBe('卡在裁剪');
    expect(stuckAt(order({ stages: [stage('METAL', 'DONE'), stage('RECEIPT', 'WAITING')] }))).toBe('等成品入库');
    expect(stuckAt(order({}))).toBe('没有厂内工序');
  });
});
