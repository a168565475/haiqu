import type { RouteLocationNamedRaw } from 'vue-router';
import type { WarehouseOverview, WarehouseQueue, WarehouseRow } from '@/types/warehouseWorkbench';

type PriorityRow = WarehouseOverview['priority'][number];

/** 货进仓库的三个来源、出仓库的两个去向 */
export const incoming: WarehouseQueue[] = ['purchase', 'returns', 'inbound'];
export const outgoing: WarehouseQueue[] = ['issue', 'dispatch'];

/** 这两类按提交日期排队等仓库办，没有约定日期，也就没有“晚” */
const submitted = new Set<WarehouseQueue>(['inbound', 'issue']);

export const handleLabels: Record<WarehouseQueue, string> = {
  purchase: '去收货',
  returns: '去收货',
  inbound: '去入库',
  issue: '去发料',
  dispatch: '去发料'
};

export type Urgency = 'late' | 'today' | 'normal';

const dayGap = (date: string, today: string) => Math.round((Date.parse(today) - Date.parse(date)) / 86400000);

export function urgency(queue: WarehouseQueue, date: string | null, today: string): Urgency {
  if (!date || submitted.has(queue)) return 'normal';
  const gap = dayGap(date, today);
  if (gap > 0) return 'late';
  return gap === 0 ? 'today' : 'normal';
}

/** 晚 3 天 / 今天到期 / 12/30 到期；车间提交的写已经等了几天 */
export function waitText(queue: WarehouseQueue, date: string | null, today: string) {
  if (!date) return '日期待定';
  const gap = dayGap(date, today);
  if (submitted.has(queue)) return gap > 0 ? `已等 ${gap} 天` : '今天提交';
  if (gap > 0) return `晚 ${gap} 天`;
  return gap === 0 ? '今天到期' : `${date.slice(5).replace('-', '/')} 到期`;
}

/** 点“去收货”“去发料”进到哪里：能定位到这张单的办理页 */
export function handlePage(queue: WarehouseQueue, row: WarehouseRow): RouteLocationNamedRaw {
  if (queue === 'purchase') return { name: 'purchase-inbounds', query: { q: row.number } };
  if (queue === 'inbound') {
    return row.kind === 'finished'
      ? { name: 'finished-goods-inventory', query: { tab: 'pending', q: row.task_number } }
      : { name: 'semi-receipt-records', query: { search: row.task_number } };
  }
  if (queue === 'issue') {
    return row.kind === 'task'
      ? { name: 'material-issues', query: { production_task_id: row.id, status: 'PENDING_REVIEW' } }
      : { name: 'material-issue-detail', params: { issueId: row.id } };
  }
  const action = queue === 'returns' ? 'return' : 'dispatch';
  return { name: 'warehouse-outsourcing-tube-detail', params: { id: row.id }, query: { action } };
}

/** 看能不能办时按所在的菜单页判断，详情页本身没有登记权限 */
export const handleMenus: Record<WarehouseQueue, string> = {
  purchase: 'purchase-inbounds',
  returns: 'warehouse-outsourcing',
  inbound: '',
  issue: 'material-issues',
  dispatch: 'warehouse-outsourcing'
};

/** 到期的单，加上车间提交后等得最久的一张；日期早的在前 */
export function firstToHandle({ priority, queues }: WarehouseOverview): PriorityRow[] {
  const waiting = [...submitted].flatMap(queue => {
    const { preview } = queues[queue];
    return preview ? [{ ...preview, queue }] : [];
  });
  return [...priority, ...waiting].sort((a, b) => (a.date ?? '9999').localeCompare(b.date ?? '9999'));
}

/** 手上一共几件、几件已经过了约定日期；一类都看不到时 total 为 null */
export function summarize({ queues }: WarehouseOverview) {
  const cards = Object.values(queues).filter(card => card.count !== null);
  if (!cards.length) return { total: null, late: 0 };
  return {
    total: cards.reduce((sum, card) => sum + (card.count ?? 0), 0),
    late: cards.reduce((sum, card) => sum + (card.breakdown.overdue ?? 0), 0)
  };
}
