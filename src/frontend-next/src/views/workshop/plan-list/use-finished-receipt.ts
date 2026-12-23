import { ref, watch } from 'vue';
import type { ComputedRef } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { PlanConfig } from './plan-config';

/** 装配计划的成品入库窗口；其他页面可带 ?receipt_plan_id= 直接打开 */
export function useFinishedReceipt(config: ComputedRef<PlanConfig>, canReceiveFinished: ComputedRef<boolean>) {
  const route = useRoute();
  const router = useRouter();
  const finishedReceiptPlanId = ref<string | null>(null);

  watch(
    [() => route.query.receipt_plan_id, () => config.value.category, canReceiveFinished],
    ([id, category, allowed]) => {
      finishedReceiptPlanId.value = allowed && category === 'ASSEMBLY' && typeof id === 'string' ? id : null;
    },
    { immediate: true }
  );

  function closeFinishedReceipt() {
    finishedReceiptPlanId.value = null;
    if (route.query.receipt_plan_id === undefined) return;
    const { receipt_plan_id: _id, ...query } = route.query;
    router.replace({ query });
  }

  return { finishedReceiptPlanId, closeFinishedReceipt };
}
