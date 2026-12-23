import type { Ref } from 'vue';
import { useRouter } from 'vue-router';
import { internalReceiptTitle } from '@/utils/internalReceipt';
import { metalReceiptPendingKey } from '@/utils/metalReceipt';
import type { MetalReceiptSource } from '@/types/internalReceipt';
import type { ScheduleItem } from '@/types/productionScheduling';
import type { WorkshopPlanAction, WorkshopPlanTask } from '../workshopPlanTasks';
import type { PendingReceipt } from './use-pending-receipt';
import type { PlanList } from './use-plan-list';

const NOT_IN_PRODUCTION = '仅生产中的订单可入库';
const inProduction = (row: ScheduleItem) => row.production_task_status === 'IN_PRODUCTION';

/** 车缝计划里数量为 0 的款没有分给本厂的部位 */
export const hasWork = (category: string, row: ScheduleItem) => category !== 'SEWING' || row.planned_quantity > 0;

/** 各车间的入库入口：只有生产中的订单能新入库，但已提交未确认的请求始终能重新进入核对 */
export function usePlanReceipts(
  { owned, pendingReceipt }: PendingReceipt,
  config: PlanList['config'],
  finishedReceiptPlanId: Ref<string | null>
) {
  const router = useRouter();

  function receiptEntryBlockReason(row: ScheduleItem): string {
    if (owned.isCurrent() && inProduction(row)) return '';
    const status = pendingReceipt(`internal-receipt-pending:${row.id}:${config.value.category}`);
    return status.reason || (status.pending ? '' : NOT_IN_PRODUCTION);
  }

  /** 依次核对每个来源：先遇到读不出的记录就停用入口，先遇到待核对的请求就沿用它 */
  function checkPending<Source>(sources: Source[], keyOf: (source: Source) => string) {
    for (const source of sources) {
      const { reason, pending } = pendingReceipt(keyOf(source));
      if (reason || pending) return { source, reason };
    }
    return null;
  }

  function finishedReceiptAction(task: WorkshopPlanTask): WorkshopPlanAction {
    const active = task.members.find(inProduction);
    // 旧版按颜色保存了待核对请求，优先从原计划进入，沿用原请求编号
    const found = checkPending(task.members, row => `assembly-receipt:${row.id}`);
    const source = found && !found.reason ? found.source : active;
    const blocked = active ? undefined : NOT_IN_PRODUCTION;
    return {
      label: '成品入库',
      reason: found ? found.reason : blocked,
      run: () => {
        if (source) finishedReceiptPlanId.value = source.id;
      }
    };
  }

  function metalReceiptAction(task: WorkshopPlanTask): WorkshopPlanAction {
    const taskSource: MetalReceiptSource = { production_task_id: task.id };
    const plans: MetalReceiptSource[] = task.members.map(row => ({ schedule_product_id: row.id }));
    // 款数变化后也要按原来源核对，不能用新请求覆盖之前未确认的提交
    const found = checkPending([taskSource, ...plans], metalReceiptPendingKey);
    const source = found && !found.reason ? found.source : { ...(plans.length > 1 ? taskSource : plans[0]) };
    const blocked = task.members.every(inProduction) ? undefined : NOT_IN_PRODUCTION;
    return {
      label: '半成品入库',
      reason: found ? found.reason : blocked,
      run: () => router.push({ name: 'internal-semi-receipt', query: { ...source, plan_category: 'METAL' } })
    };
  }

  function clothReceiptAction({ members }: WorkshopPlanTask): WorkshopPlanAction {
    const { category } = config.value;
    const available = members.some(
      row => !receiptEntryBlockReason(row) && (hasWork(category, row) || !inProduction(row))
    );
    return {
      label: internalReceiptTitle(category),
      reason: available ? undefined : receiptEntryBlockReason(members[0]!) || '尚无分配给本厂的部位',
      run: () =>
        router.push({
          name: 'internal-semi-receipt',
          query: { schedule_id: members[0]!.schedule_id, plan_category: category }
        })
    };
  }

  return { finishedReceiptAction, metalReceiptAction, clothReceiptAction };
}

export type PlanReceipts = ReturnType<typeof usePlanReceipts>;
