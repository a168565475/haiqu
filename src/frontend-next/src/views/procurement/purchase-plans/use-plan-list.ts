import { computed, onBeforeUnmount } from 'vue';
import { fetchPurchasePlans } from '@/api/purchasePlans';
import { useListPage } from '@/hooks/use-list-page';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { DeliveryFollowUp } from '@/types/deliveryReminders';
import type { PurchasePlanCategory, PurchasePlanRow } from '@/types/purchasePlans';

/** 空串表示默认值：管材、全部交期状态 */
const emptyFilters = () => ({ category: '', task_number: '', q: '', follow_up: '', owner: '' });

const toCategory = (value: string): PurchasePlanCategory => (value === 'FABRIC' ? 'FABRIC' : 'TUBE');

export function usePlanList(onLoad: () => void) {
  let request: AbortController | undefined;

  const list = useListPage<PurchasePlanRow, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      onLoad();
      request?.abort();
      request = new AbortController();
      const { data, total } = await fetchPurchasePlans(
        {
          category: toCategory(filters.category),
          task_number: filters.task_number,
          q: filters.q,
          follow_up: (filters.follow_up || 'ALL') as DeliveryFollowUp,
          owner: filters.owner,
          page,
          page_size: pageSize
        },
        request.signal
      );
      return { data, meta: { total, total_pages: Math.ceil(total / pageSize) } };
    },
    errorMessage: error => workbenchErrorMessage(error, '读取采购计划表')
  });
  const { draft, state } = list;

  const category = computed(() => toCategory(state.filters.category));
  const followUp = computed<DeliveryFollowUp>({
    get: () => (draft.follow_up || 'ALL') as DeliveryFollowUp,
    set: value => {
      draft.follow_up = value === 'ALL' ? '' : value;
    }
  });

  /** 切换材料时沿用已经查询过的条件，不带上还没查询的输入 */
  function selectTab(next: PurchasePlanCategory) {
    if (next === category.value) return;
    const value = next === 'TUBE' ? '' : next;
    draft.category = value;
    state.filters.category = value;
    state.page = 1;
    list.rows.value = [];
    list.total.value = 0;
    list.load();
  }

  /** 重置只清条件，不离开当前材料 */
  function reset() {
    Object.assign(draft, emptyFilters(), { category: state.filters.category });
    return list.search();
  }

  onBeforeUnmount(() => request?.abort());

  return { ...list, category, followUp, selectTab, reset };
}
