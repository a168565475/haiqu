import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import { fetchProductionDashboard } from '@/api/productionDashboard';
import type {
  ProductionDashboardPayload,
  ProductionDashboardQuery,
  ProductionDashboardTasks
} from '@/types/productionDashboard';
import { isForbiddenError } from './use-dashboard';
import type { Dashboard } from './use-dashboard';

export const DUE_PAGE_SIZE = 20;

/** 点某一天看当天到期的全部任务；主页面的数据保持不变 */
export function useDueDay(dashboard: Dashboard) {
  const selectedDate = ref('');
  const dateDialog = ref(false);
  const dateData = shallowRef<ProductionDashboardTasks | null>(null);
  const dateLoading = ref(false);
  const dateError = ref('');
  const dateForbidden = ref(false);
  const datePage = ref(1);
  let query: ProductionDashboardQuery = {};
  let controller: AbortController | undefined;
  let sequence = 0;

  const dateState = computed(() => {
    if (dateLoading.value) return 'loading';
    if (dateForbidden.value) return 'forbidden';
    if (dateError.value) return 'error';
    return dateData.value?.items.length ? 'ready' : 'empty';
  });

  function show({ sections: { tasks } }: ProductionDashboardPayload) {
    if (tasks.state === 'FORBIDDEN') dateForbidden.value = true;
    else if (tasks.state === 'UNKNOWN') dateError.value = tasks.reason || '日期任务明细暂不可用，请重试。';
    else dateData.value = tasks.data;
  }

  async function loadDate(page: number) {
    controller?.abort();
    const request = new AbortController();
    controller = request;
    sequence += 1;
    const current = sequence;
    datePage.value = page;
    dateLoading.value = true;
    dateError.value = '';
    dateForbidden.value = false;
    dateData.value = null;
    try {
      const result = await fetchProductionDashboard({ ...query, task_page: page }, request.signal);
      if (current !== sequence) return;
      dashboard.clearRevokedSections(result);
      show(result);
    } catch (error) {
      if (current !== sequence || request.signal.aborted) return;
      if (isForbiddenError(error)) dashboard.clearProtectedData();
      else dateError.value = '日期任务明细加载失败，请重试。';
    } finally {
      if (current === sequence) dateLoading.value = false;
    }
  }

  function openDay(date: string) {
    selectedDate.value = date;
    query = { ...dashboard.data.value?.filters, focus: 'ALL', task_date: date };
    dateDialog.value = true;
    loadDate(1);
  }

  watch(
    dateDialog,
    visible => {
      if (visible) return;
      sequence += 1;
      controller?.abort();
      dateData.value = null;
      dateLoading.value = false;
      dateError.value = '';
      dateForbidden.value = false;
      datePage.value = 1;
      query = {};
    },
    { flush: 'sync' }
  );
  watch(
    dashboard.resets,
    () => {
      dateDialog.value = false;
    },
    { flush: 'sync' }
  );
  onBeforeUnmount(() => {
    sequence += 1;
    controller?.abort();
  });

  return {
    selectedDate,
    dateDialog,
    dateData,
    dateLoading,
    dateError,
    datePage,
    dateState,
    loadDate,
    openDay
  };
}

export type DueDay = ReturnType<typeof useDueDay>;
