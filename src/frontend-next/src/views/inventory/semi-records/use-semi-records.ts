import { computed, watch } from 'vue';
import { useRoute } from 'vue-router';
import { fetchSemiReceiptRecords } from '@/api/internalReceipts';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { SemiReceiptRecord } from '@/types/internalReceipt';

const emptyFilters = () => ({ search: '', source: '', dates: [] as string[], pending: false });

export const recordErrorMessage = (error: unknown) => apiErrorMessage(error, { fallback: '请求失败，请重试。' });

/** 入库、出库两条路由共用；带着产品线进来时只看那一款 */
export function useSemiRecords() {
  const route = useRoute();
  const outgoing = computed(() => route.name === 'semi-outbound-records' || route.query.direction === 'OUT');
  const productLineId = computed(() =>
    typeof route.query.product_line_id === 'string' ? route.query.product_line_id : ''
  );

  const list = useListPage<SemiReceiptRecord, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      const { items, total } = await fetchSemiReceiptRecords({
        direction: outgoing.value ? 'OUT' : 'IN',
        page,
        page_size: pageSize,
        source: filters.source,
        search: filters.search,
        date_from: filters.dates[0],
        date_to: filters.dates[1],
        product_line_id: productLineId.value || undefined,
        pending: (!outgoing.value && filters.pending) || undefined
      });
      // 当前页已经没有记录时回到第一页
      const emptied = !outgoing.value && page > 1 && !items.length;
      return { data: items, meta: { total, total_pages: emptied ? 1 : Math.ceil(total / pageSize) } };
    },
    errorMessage: recordErrorMessage
  });

  // 同一页签里换了方向或产品线，按新打开处理。必须同步执行：useListPage 也监听地址栏，
  // 等它先执行会把旧筛选写回新地址
  watch(
    [outgoing, productLineId],
    () => {
      const { search, source, dates, pending } = route.query;
      Object.assign(list.draft, {
        search: typeof search === 'string' ? search : '',
        source: typeof source === 'string' ? source : '',
        dates: typeof dates === 'string' && dates ? dates.split(',') : [],
        pending: pending === '1'
      });
      list.search();
    },
    { flush: 'sync' }
  );

  return { ...list, outgoing, productLineId };
}
