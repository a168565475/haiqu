import { computed } from 'vue';
import { fetchFinishedOverview } from '@/api/finishedOverview';
import { useAuthStore } from '@/stores/auth';
import { useRequest } from '@/views/workbench/components/use-request';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import { groupOrders } from './board';

/** 在库全是旧货时，即使有任务单也按入库批次出库。 */
export function overviewOutboundQuery(order: FinishedOverviewOrder): Record<string, string> | null {
  if (order.receipt_ids.length) return { receipt_ids: order.receipt_ids.join(',') };
  if (order.task_id) return { production_task_id: order.task_id };
  return null;
}

export function useFinishedOverview() {
  const auth = useAuthStore();
  const { data, error, retry, refresh } = useRequest(
    [() => auth.identityGeneration],
    fetchFinishedOverview,
    '加载成品概况'
  );
  const groups = computed(() => groupOrders(data.value?.orders ?? []));

  return { data, error, retry, refresh, groups };
}
