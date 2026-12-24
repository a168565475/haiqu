import type { Ref } from 'vue';
import { useRouter } from 'vue-router';
import { internalReceiptTitle } from '@/utils/internalReceipt';
import type { WorkshopPlanAction, WorkshopPlanTask } from '../workshopPlanTasks';
import { clothEntry, finishedEntry, metalEntry } from './plan-receipt';
import type { PendingReceipt } from './use-pending-receipt';
import type { PlanList } from './use-plan-list';

/** 各车间的入库入口：只有生产中的订单能新入库，但已提交未确认的请求始终能重新进入核对 */
export function usePlanReceipts(
  pending: PendingReceipt,
  config: PlanList['config'],
  finishedReceiptPlanId: Ref<string | null>
) {
  const router = useRouter();

  function finishedReceiptAction(task: WorkshopPlanTask): WorkshopPlanAction {
    const { planId, reason } = finishedEntry(task, pending);
    return {
      label: '成品入库',
      reason,
      run: () => {
        if (planId) finishedReceiptPlanId.value = planId;
      }
    };
  }

  function metalReceiptAction(task: WorkshopPlanTask): WorkshopPlanAction {
    const { query, reason } = metalEntry(task, pending);
    return { label: '半成品入库', reason, run: () => router.push({ name: 'internal-semi-receipt', query }) };
  }

  function clothReceiptAction(task: WorkshopPlanTask): WorkshopPlanAction {
    const { category } = config.value;
    const { query, reason } = clothEntry(task, category, pending);
    return {
      label: internalReceiptTitle(category),
      reason,
      run: () => router.push({ name: 'internal-semi-receipt', query })
    };
  }

  return { finishedReceiptAction, metalReceiptAction, clothReceiptAction };
}

export type PlanReceipts = ReturnType<typeof usePlanReceipts>;
