import { onBeforeUnmount, ref, watch } from 'vue';
import { fetchWorkshopDailyReport } from '@/api/workshopDailyReport';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { WorkshopDailyPage, WorkshopDailyRow, WorkshopDailyTable } from '@/types/workshopDailyReport';

interface DailyQuery {
  report: WorkshopDailyTable;
  date: string;
  taskNumber: string;
}

/** 一张日报表的读取和翻页；条件变化时中止上一次请求并回到第一页 */
export function useDailyTable(query: () => DailyQuery) {
  const rows = ref<WorkshopDailyRow[]>([]);
  const meta = ref<WorkshopDailyPage['meta']>();
  const loading = ref(false);
  const errorMessage = ref('');
  let controller: AbortController | undefined;

  async function load(page = 1) {
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    const { report, date, taskNumber } = query();
    loading.value = true;
    errorMessage.value = '';
    rows.value = [];
    try {
      const result = await fetchWorkshopDailyReport({ report, date, task_number: taskNumber, page }, signal);
      if (signal.aborted) return;
      rows.value = result.data;
      meta.value = result.meta;
    } catch (error) {
      if (signal.aborted) return;
      meta.value = undefined;
      errorMessage.value = workbenchErrorMessage(error, '加载车间日报');
    } finally {
      if (!signal.aborted) loading.value = false;
    }
  }

  watch(
    () => Object.values(query()),
    () => load(),
    { immediate: true }
  );
  onBeforeUnmount(() => controller?.abort());

  return { rows, meta, loading, errorMessage, load };
}
