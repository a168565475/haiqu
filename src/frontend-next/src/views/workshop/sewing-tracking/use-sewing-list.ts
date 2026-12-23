import { computed, onBeforeUnmount } from 'vue';
import { fetchSewingTracking } from '@/api/sewingTracking';
import { useListPage } from '@/hooks/use-list-page';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { DeliveryFollowUp } from '@/types/deliveryReminders';
import type { SewingTrackingRow } from '@/types/sewingTracking';

/** follow_up 空串表示全部交期状态 */
const emptyFilters = () => ({ task_number: '', follow_up: '', owner: '' });

export function useSewingList() {
  let request: AbortController | undefined;

  const list = useListPage<SewingTrackingRow, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    fetch({ filters, page, pageSize }) {
      request?.abort();
      request = new AbortController();
      return fetchSewingTracking(
        {
          task_number: filters.task_number,
          follow_up: (filters.follow_up || 'ALL') as DeliveryFollowUp,
          owner: filters.owner,
          page,
          page_size: pageSize
        },
        request.signal
      );
    },
    errorMessage: error => workbenchErrorMessage(error, '加载布面跟踪单')
  });
  const { draft } = list;

  const followUp = computed<DeliveryFollowUp>({
    get: () => (draft.follow_up || 'ALL') as DeliveryFollowUp,
    set: value => {
      draft.follow_up = value === 'ALL' ? '' : value;
    }
  });

  onBeforeUnmount(() => request?.abort());

  return { ...list, followUp };
}
