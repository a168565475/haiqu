import { computed, onBeforeUnmount } from 'vue';
import { fetchMaterialTracking } from '@/api/materialTracking';
import { useListPage } from '@/hooks/use-list-page';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { MaterialTrackingRow } from '@/types/materialTracking';

const emptyFilters = () => ({ task_number: '' });

export function useTrackingList(onLoad: () => void) {
  let request: AbortController | undefined;

  const list = useListPage<MaterialTrackingRow, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    fetch({ filters, page, pageSize }) {
      onLoad();
      request?.abort();
      request = new AbortController();
      return fetchMaterialTracking({ task_number: filters.task_number, page, page_size: pageSize }, request.signal);
    },
    errorMessage: error => workbenchErrorMessage(error, '加载材料跟踪')
  });
  const taskNumber = computed(() => list.state.filters.task_number);

  onBeforeUnmount(() => request?.abort());

  return { ...list, taskNumber };
}
