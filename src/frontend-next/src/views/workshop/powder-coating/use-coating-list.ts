import { computed, onBeforeUnmount } from 'vue';
import { fetchPowderCoatingMovements } from '@/api/powderCoating';
import { useListPage } from '@/hooks/use-list-page';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { DeliveryFollowUp } from '@/types/deliveryReminders';
import type { PowderCoatingDirection, PowderCoatingRow } from '@/types/powderCoating';

/** 空串表示默认值：喷塑发出、全部交期状态 */
const emptyFilters = () => ({ direction: '', task_number: '', follow_up: '', owner: '' });

export const tabs: Record<PowderCoatingDirection, { label: string; date: string; quantity: string }> = {
  dispatch: { label: '喷塑发出', date: '发出日期', quantity: '本次实发数量' },
  receipt: { label: '喷塑收入', date: '入库日期', quantity: '本次实收数量' }
};

const toDirection = (value: string): PowderCoatingDirection => (value === 'receipt' ? 'receipt' : 'dispatch');

export function useCoatingList() {
  let request: AbortController | undefined;

  const list = useListPage<PowderCoatingRow, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    fetch({ filters, page, pageSize }) {
      request?.abort();
      request = new AbortController();
      return fetchPowderCoatingMovements(
        {
          task_number: filters.task_number,
          follow_up: (filters.follow_up || 'ALL') as DeliveryFollowUp,
          owner: filters.owner,
          direction: toDirection(filters.direction),
          page,
          page_size: pageSize
        },
        request.signal
      );
    },
    errorMessage: error => workbenchErrorMessage(error, '查询喷塑收发')
  });
  const { draft, state } = list;

  const direction = computed(() => toDirection(state.filters.direction));
  const activeTab = computed(() => tabs[direction.value]);
  const emptyText = computed(() => {
    const { task_number: taskNumber, owner, follow_up: status } = state.filters;
    return `暂无${taskNumber || owner || status ? '符合条件的' : ''}${activeTab.value.label}记录`;
  });
  const followUp = computed<DeliveryFollowUp>({
    get: () => (draft.follow_up || 'ALL') as DeliveryFollowUp,
    set: value => {
      draft.follow_up = value === 'ALL' ? '' : value;
    }
  });

  /** 切换收发时沿用已经查询过的条件，不带上还没查询的输入 */
  function selectTab(tab: PowderCoatingDirection) {
    if (tab === direction.value) return;
    const value = tab === 'dispatch' ? '' : tab;
    draft.direction = value;
    state.filters.direction = value;
    state.page = 1;
    list.rows.value = [];
    list.total.value = 0;
    list.load();
  }

  /** 重置只清条件，不离开当前页签 */
  function reset() {
    Object.assign(draft, emptyFilters(), { direction: state.filters.direction });
    return list.search();
  }

  onBeforeUnmount(() => request?.abort());

  return { ...list, direction, activeTab, emptyText, followUp, selectTab, reset };
}
