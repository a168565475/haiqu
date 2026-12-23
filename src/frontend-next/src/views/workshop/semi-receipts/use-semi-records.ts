import { computed, watch } from 'vue';
import { useRoute } from 'vue-router';
import { fetchSemiReceiptRecords } from '@/api/internalReceipts';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { SemiReceiptRecord } from '@/types/internalReceipt';

const emptyFilters = () => ({ search: '', dates: [] as string[] });

export const receiptErrorMessage = (error: unknown) => apiErrorMessage(error, { fallback: '请求失败，请重试。' });

/** 车间只看厂内入库；从排产带着产品线进来时只看那一款 */
export function useSemiRecords(onScopeChange: () => void) {
  const route = useRoute();
  const productLineId = computed(() =>
    typeof route.query.product_line_id === 'string' ? route.query.product_line_id : ''
  );

  const list = useListPage<SemiReceiptRecord, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      const { items, total } = await fetchSemiReceiptRecords({
        direction: 'IN',
        source: 'INTERNAL',
        page,
        page_size: pageSize,
        search: filters.search,
        date_from: filters.dates[0],
        date_to: filters.dates[1],
        product_line_id: productLineId.value || undefined
      });
      // 当前页已经没有记录时回到第一页
      const emptied = page > 1 && !items.length;
      return { data: items, meta: { total, total_pages: emptied ? 1 : Math.ceil(total / pageSize) } };
    },
    errorMessage: receiptErrorMessage
  });

  // 同一页签里换了产品线，按新打开处理。必须同步执行：useListPage 也监听地址栏，
  // 等它先执行会把旧筛选写回新地址
  watch(
    productLineId,
    () => {
      const { search, dates } = route.query;
      onScopeChange();
      Object.assign(list.draft, {
        search: typeof search === 'string' ? search : '',
        dates: typeof dates === 'string' && dates ? dates.split(',') : []
      });
      list.search();
    },
    { flush: 'sync' }
  );

  return list;
}
