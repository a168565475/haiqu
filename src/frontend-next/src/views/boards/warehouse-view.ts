import type { BoardSection, WarehouseBoardMovements, WarehouseBoardPayload, WarehouseBoardStock } from '@/types/boards';
import { shortDate, withUnit } from './format';
import type { BoardMetric, BoardRow } from './types';

const flowLimit = 40;

/** 今日某类单据的笔数；这一块无权查看时为空 */
const kindCount = (section: BoardSection<WarehouseBoardMovements> | undefined, kind: string) =>
  section?.data ? (section.data.today_kinds[kind] ?? 0) : null;

export function warehouseMetrics(data: WarehouseBoardPayload | undefined): BoardMetric[] {
  const stock = data?.stock.data;
  const queues = data?.queues;
  return [
    { label: '在库材料种数', value: stock ? stock.raw_count + stock.semi_count : null, tone: 'accent' },
    { label: '待收货单数', value: queues?.purchase ?? null, tone: 'warn' },
    { label: '待发料任务数', value: queues?.issue ?? null, tone: 'warn' },
    { label: '今日入库笔数', value: data?.inbound.data?.today ?? null, tone: 'accent' },
    { label: '今日采购入库', value: kindCount(data?.inbound, 'MATERIAL_INBOUND') },
    { label: '今日采购退货', value: kindCount(data?.outbound, 'PURCHASE_RETURN') },
    { label: '今日出库笔数', value: data?.outbound.data?.today ?? null, tone: 'accent' },
    { label: '今日车间领料', value: kindCount(data?.outbound, 'MATERIAL_ISSUE') },
    { label: '外发待质检单数', value: queues?.quality ?? null, tone: 'warn' }
  ];
}

export const stockRows = (stock: WarehouseBoardStock | null | undefined): BoardRow[] =>
  (stock?.items ?? []).map(row => ({
    name: row.name,
    specification: row.specification || '—',
    category: row.category,
    warehouse: row.warehouse,
    quantity: withUnit(row.quantity, row.unit)
  }));

export const stockAges = (stock: WarehouseBoardStock | null | undefined) =>
  (stock?.ages ?? []).map(row => ({ name: row.name, value: row.count }));

export const materialRanking = (movements: WarehouseBoardMovements | null | undefined) =>
  (movements?.ranking ?? []).map(row => ({ name: row.name, value: row.count }));

/** 出库和入库合成一张流水，最近的在前 */
export function movementRows(data: Pick<WarehouseBoardPayload, 'inbound' | 'outbound'> | undefined): BoardRow[] {
  return [...(data?.inbound.data?.recent ?? []), ...(data?.outbound.data?.recent ?? [])]
    .sort((left, right) => right.date.localeCompare(left.date) || right.occurred_at.localeCompare(left.occurred_at))
    .slice(0, flowLimit)
    .map(row => ({
      date: shortDate(row.date),
      number: row.number || '—',
      name: row.name,
      specification: row.specification || '—',
      quantity: `${row.direction === 'IN' ? '+' : '−'}${withUnit(row.quantity, row.unit)}`,
      type: row.type,
      warehouse: row.warehouse
    }));
}
