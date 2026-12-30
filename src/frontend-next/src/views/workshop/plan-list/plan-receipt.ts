import { metalReceiptPendingKey } from '@/utils/metalReceipt';
import type { MetalReceiptSource } from '@/types/internalReceipt';
import type { ScheduleItem } from '@/types/productionScheduling';
import type { WorkshopPlanTask } from '../workshopPlanTasks';
import { hasWork } from './plan-issue';
import type { PendingReceipt } from './use-pending-receipt';

const NOT_IN_PRODUCTION = '仅生产中的订单可入库';
export const inProduction = (row: ScheduleItem) => row.production_task_status === 'IN_PRODUCTION';

/** 依次核对每个来源：先遇到读不出的记录就停用入口，先遇到待核对的请求就沿用它 */
function checkPending<Source>(
  { pendingReceipt }: PendingReceipt,
  sources: Source[],
  keyOf: (source: Source) => string
) {
  for (const source of sources) {
    const { reason, pending } = pendingReceipt(keyOf(source));
    if (reason || pending) return { source, reason };
  }
  return null;
}

/** 装配的成品入库：从哪一款进，不能办时写明原因 */
export function finishedEntry(task: WorkshopPlanTask, pending: PendingReceipt) {
  const active = task.members.find(inProduction);
  // 旧版按颜色保存了待核对请求，优先从原计划进入，沿用原请求编号
  const found = checkPending(pending, task.members, row => `assembly-receipt:${row.id}`);
  const source = found && !found.reason ? found.source : active;
  const blocked = active ? undefined : NOT_IN_PRODUCTION;
  return { planId: source?.id, reason: found ? found.reason : blocked };
}

/** 金工的半成品入库：多款按整张任务，单款按这一款 */
export function metalEntry(task: WorkshopPlanTask, pending: PendingReceipt) {
  const taskSource: MetalReceiptSource = { production_task_id: task.id };
  const plans: MetalReceiptSource[] = task.members.map(row => ({ schedule_product_id: row.id }));
  // 款数变化后也要按原来源核对，不能用新请求覆盖之前未确认的提交
  const found = checkPending(pending, [taskSource, ...plans], metalReceiptPendingKey);
  const source = found && !found.reason ? found.source : { ...(plans.length > 1 ? taskSource : plans[0]) };
  const blocked = task.members.every(inProduction) ? undefined : NOT_IN_PRODUCTION;
  return { query: { ...source, plan_category: 'METAL' }, reason: found ? found.reason : blocked };
}

/** 裁片、车缝入库：按排产单进，进去再选颜色 */
export function clothEntry({ members }: WorkshopPlanTask, category: string, pending: PendingReceipt) {
  function blockReason(row: ScheduleItem): string {
    if (pending.owned.isCurrent() && inProduction(row)) return '';
    const status = pending.pendingReceipt(`internal-receipt-pending:${row.id}:${category}`);
    return status.reason || (status.pending ? '' : NOT_IN_PRODUCTION);
  }
  const available = members.some(row => !blockReason(row) && (hasWork(category, row) || !inProduction(row)));
  return {
    query: { schedule_id: members[0]!.schedule_id, plan_category: category },
    reason: available ? undefined : blockReason(members[0]!) || '这款的车缝部位都已外发'
  };
}
