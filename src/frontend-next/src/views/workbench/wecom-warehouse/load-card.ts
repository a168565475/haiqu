import { getWarehouseDetail, getWarehouseOverview } from '@/api/warehouseWorkbench';
import type { WarehouseQueue, WarehouseRow } from '@/types/warehouseWorkbench';
import type { CardSnapshot } from '@/types/wecomWorkbench';
import { quantity, queueLabels, rowIdentity } from '@/views/workbench/WarehouseWorkbenchDisplay';

export const cardQueues = [
  { key: 'purchase', label: '采购待收货', unit: '张采购单' },
  { key: 'issue', label: '生产待发料', unit: '个生产任务' },
  { key: 'inbound', label: '交仓待入库', unit: '张入库单' }
] as const;

/** 优先单里第一项还有欠数的物品；同单有多个到货日时只看优先的那一天 */
async function outstandingLine(row: WarehouseRow & { queue: WarehouseQueue }, signal: AbortSignal) {
  const { lines } = await getWarehouseDetail(row, signal);
  const line = lines.find(
    item =>
      item.remaining !== null && Number(item.remaining) > 0 && (row.queue !== 'purchase' || item.date === row.date)
  );
  return line ? `${line.name} · ${queueLabels[row.queue].remaining} ${quantity(line.remaining, line.unit)}` : '';
}

/** 先显示三个数量和优先单，再补上优先单具体欠什么 */
export async function loadWarehouseCard(signal: AbortSignal, show: (snapshot: CardSnapshot) => void) {
  const data = await getWarehouseOverview(signal);
  const result: CardSnapshot = {
    counts: cardQueues.map(({ key }) => (data.queues[key].available ? data.queues[key].count : null))
  };
  const row = data.priority[0];
  if (!row) return result;
  const priority = {
    id: row.id,
    kind: row.kind,
    queue: row.queue,
    number: rowIdentity(row),
    title: [queueLabels[row.queue].title, row.party].filter(Boolean).join(' · '),
    detailFailed: false
  };
  show({ ...result, priority });
  try {
    priority.title = (await outstandingLine(row, signal)) || priority.title;
  } catch (cause) {
    if (signal.aborted) throw cause;
    priority.detailFailed = true;
  }
  return { ...result, priority };
}
