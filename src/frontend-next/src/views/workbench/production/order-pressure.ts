import type { BoardStage, ProductionBoardOrder, ProductionBoardOrders } from '@/types/boards';

const processes = [
  { key: 'METAL', name: '金工' },
  { key: 'CUTTING', name: '裁剪' },
  { key: 'SEWING', name: '车缝' },
  { key: 'ASSEMBLY', name: '装配' }
];

export interface Pressure {
  key: string;
  name: string;
  /** 这道工序还没做完的单数，其中 late 单已过计划日期 */
  total: number;
  late: number;
}

const unfinished = (order: ProductionBoardOrder, key: string) =>
  order.stages.find(stage => stage.key === key && stage.state !== 'DONE');

/** 每道工序压了几张没做完的单；还没排产的单独一行，按交期算过没过 */
export function processPressure({ items }: ProductionBoardOrders): Pressure[] {
  const rows = processes.map(({ key, name }) => {
    const stages = items.map(order => unfinished(order, key)).filter((stage): stage is BoardStage => Boolean(stage));
    return { key, name, total: stages.length, late: stages.filter(stage => stage.overdue).length };
  });
  const waiting = items.filter(order => !order.scheduled);
  const late = waiting.filter(order => (order.days_to_due ?? 0) < 0).length;
  return [...rows, { key: 'UNSCHEDULED', name: '还没排产', total: waiting.length, late }];
}

/** 这张单卡在哪：按工序先后，第一道没做完的 */
export function stuckAt(order: ProductionBoardOrder) {
  if (!order.scheduled) return '还没排产';
  const stage = processes.map(({ key }) => unfinished(order, key)).find(Boolean);
  if (stage) return `卡在${stage.label}`;
  return order.stages.some(item => item.key === 'RECEIPT' && item.state !== 'DONE') ? '等成品入库' : '没有厂内工序';
}

export const openOrders = ({ counts }: ProductionBoardOrders) => counts.waiting + counts.working + counts.paused;
