import { computed, ref, watch } from 'vue';
import { fetchOutsourcePayables } from '@/api/financeOutsourcePayables';
import { useListPage } from '@/hooks/use-list-page';
import type {
  OutsourcePayable,
  OutsourcePayableSource,
  OutsourcePayableStatus
} from '@/types/financeOutsourcePayables';
import { loadMessage } from '../shared/request-error';

const DEFAULT_STATUS: OutsourcePayableStatus = 'WAITING_PRICE';

/** 外发业务单应付：来源、归属月份、状态筛选和各状态数量 */
export function useBusinessList(enabled: () => boolean) {
  const statusCounts = ref<Partial<Record<string, number>>>({});

  const list = useListPage<OutsourcePayable, Record<'q' | 'source_kind' | 'month' | 'status', string>>({
    // 状态留空就是待核价，地址栏里不写默认状态
    filters: () => ({ q: '', source_kind: '', month: '', status: '' }),
    ordering: '',
    errorMessage: error => loadMessage(error, '外发应付加载失败，请重试。'),
    refreshOnReturn: true,
    async fetch({ filters, page, pageSize }) {
      if (!enabled()) return { data: [], meta: { total: 0, total_pages: 0 } };
      const result = await fetchOutsourcePayables({
        q: filters.q || undefined,
        month: filters.month || undefined,
        source_kind: (filters.source_kind || undefined) as OutsourcePayableSource | undefined,
        status: (filters.status || DEFAULT_STATUS) as OutsourcePayableStatus,
        page,
        page_size: pageSize
      });
      if (result.status_counts) statusCounts.value = result.status_counts;
      return result;
    }
  });

  const status = computed({
    get: () => (list.state.filters.status || DEFAULT_STATUS) as OutsourcePayableStatus,
    set: value => {
      list.state.filters.status = value === DEFAULT_STATUS ? '' : value;
      list.draft.status = list.state.filters.status;
      list.changePage(1);
    }
  });
  const filtered = computed(() => {
    const { q, month, source_kind: sourceKind } = list.state.filters;
    return Boolean(q || month || sourceKind);
  });

  watch(enabled, value => value && list.load(), { immediate: true });

  return { ...list, statusCounts, status, filtered };
}
