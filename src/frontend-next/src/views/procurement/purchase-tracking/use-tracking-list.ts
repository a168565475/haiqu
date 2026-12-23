import { onBeforeUnmount, ref } from 'vue';
import type { Ref } from 'vue';
import {
  fetchPurchaseTrackingArrivals,
  fetchPurchaseTrackingCoverage,
  fetchPurchaseTrackingFilterOptions
} from '@/api/purchaseTracking';
import { apiErrorMessage } from '@/utils/api-error';
import type {
  PurchaseTrackingArrival,
  PurchaseTrackingCoverage,
  PurchaseTrackingFilterOptions
} from '@/types/purchaseTracking';
import type { useTrackingQuery } from './use-tracking-query';

type QueryState = Pick<ReturnType<typeof useTrackingQuery>, 'mode' | 'purchaseScope' | 'query'>;

const FORBIDDEN = '当前账号无权查看这些采购记录，请检查权限后重试。';

/** 采购跟踪和采购提醒的清单、生产订单选项 */
export function useTrackingList({ mode, purchaseScope, query }: QueryState, canView: Ref<boolean>, title: Ref<string>) {
  const arrivals = ref<PurchaseTrackingArrival[]>([]);
  const coverage = ref<PurchaseTrackingCoverage[]>([]);
  const total = ref(0);
  const loading = ref(false);
  const errorMessage = ref('');
  const tasks = ref<PurchaseTrackingFilterOptions['production_tasks']>([]);
  const optionsError = ref('');

  let listController: AbortController | undefined;
  let optionsController: AbortController | undefined;

  /** 返回 true 表示本次结果已显示；被后来的请求取代时返回 false */
  async function load(): Promise<boolean> {
    listController?.abort();
    arrivals.value = [];
    coverage.value = [];
    total.value = 0;
    loading.value = false;
    errorMessage.value = '';
    if (!canView.value) return false;
    const controller = new AbortController();
    const { signal } = controller;
    listController = controller;
    loading.value = true;
    try {
      if (mode.value === 'arrival') {
        const result = await fetchPurchaseTrackingArrivals(query.value, signal);
        if (signal.aborted) return false;
        arrivals.value = result.data;
        total.value = result.meta.total;
      } else {
        const result = await fetchPurchaseTrackingCoverage(query.value, signal);
        if (signal.aborted) return false;
        coverage.value = result.data;
        total.value = result.meta.total;
      }
      return true;
    } catch (cause) {
      if (!signal.aborted) {
        errorMessage.value = apiErrorMessage(cause, {
          forbidden: FORBIDDEN,
          fallback: `${title.value}加载失败，请重试。`
        });
      }
      return false;
    } finally {
      if (!signal.aborted) loading.value = false;
    }
  }

  async function loadOptions() {
    optionsController?.abort();
    optionsError.value = '';
    tasks.value = [];
    if (!canView.value) return;
    const controller = new AbortController();
    const { signal } = controller;
    optionsController = controller;
    try {
      const result = await (purchaseScope.value
        ? fetchPurchaseTrackingFilterOptions(signal, purchaseScope.value)
        : fetchPurchaseTrackingFilterOptions(signal));
      if (!signal.aborted) tasks.value = result.production_tasks;
    } catch (cause) {
      if (signal.aborted) return;
      optionsError.value = apiErrorMessage(cause, { forbidden: FORBIDDEN, fallback: '生产订单筛选选项加载失败。' });
    }
  }

  onBeforeUnmount(() => {
    listController?.abort();
    optionsController?.abort();
  });

  return { arrivals, coverage, total, loading, errorMessage, tasks, optionsError, load, loadOptions };
}
