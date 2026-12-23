import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchFinishedRecords } from '@/api/finishedReceipts';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { FinishedRecord } from '@/types/finishedReceipts';

/** 仓库和库区没有筛选控件，只接收其他页面带来的条件 */
const emptyFilters = () => ({ q: '', warehouse_id: '', zone_id: '' });
const scopeKeys = ['schedule_product_id', 'production_task_id', 'product_line_id'] as const;

export const recordErrorMessage = (error: unknown) => apiErrorMessage(error, { fallback: '记录读取失败，请重试。' });

/** 车间只看装配入库；从装配计划或任务进来时只看那一张单 */
export function useFinishedRecords(onScopeChange: () => void) {
  const route = useRoute();
  const router = useRouter();
  const queryText = (key: string) => {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  };
  const scoped = computed(() => Boolean(queryText('schedule_product_id') || queryText('production_task_id')));

  const list = useListPage<FinishedRecord, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      const { items, total } = await fetchFinishedRecords({
        q: filters.q,
        warehouse_id: filters.warehouse_id || undefined,
        zone_id: filters.zone_id || undefined,
        source: 'ASSEMBLY',
        exclude_sample: true,
        group_by_submission: true,
        page,
        page_size: pageSize,
        ...Object.fromEntries(scopeKeys.map(key => [key, queryText(key) || undefined]))
      });
      return { data: items, meta: { total, total_pages: Math.ceil(total / pageSize) } };
    },
    errorMessage: recordErrorMessage
  });

  // 同一页签里换了计划或任务，按新打开处理。必须同步执行：useListPage 也监听地址栏，
  // 等它先执行会把旧筛选写回新地址
  watch(
    () => scopeKeys.map(queryText).join('|'),
    () => {
      onScopeChange();
      Object.assign(list.draft, {
        q: queryText('q'),
        warehouse_id: queryText('warehouse_id'),
        zone_id: queryText('zone_id')
      });
      list.search();
    },
    { flush: 'sync' }
  );

  async function clearPlan() {
    await router.replace({ query: {} });
  }

  return { ...list, scoped, clearPlan };
}
