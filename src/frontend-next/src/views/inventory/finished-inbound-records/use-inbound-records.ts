import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchFinishedRecords } from '@/api/finishedReceipts';
import { fetchFinishedGoodsFilterOptions } from '@/api/inventory';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { FinishedRecord } from '@/types/finishedReceipts';
import type { MaterialReceivingOptions } from '@/types/inventory';

/** 已入库是只读的历史记录；待入库在成品汇总里分配库位、确认或删除 */
export type WarehouseStatus = 'CONFIRMED' | 'PENDING';

const emptyFilters = () => ({ q: '', warehouse_id: '', zone_id: '', source: '' });
const scopeKeys = ['schedule_product_id', 'production_task_id', 'product_line_id'];

export const recordErrorMessage = (error: unknown, fallback = '记录读取失败，请重试。') =>
  apiErrorMessage(error, { fallback });

export function useInboundRecords(status: WarehouseStatus) {
  const route = useRoute();
  const router = useRouter();
  const queryText = (key: string) => {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  };
  const scope = computed(() => scopeKeys.map(queryText).join('|'));
  const scoped = computed(() => Boolean(queryText('schedule_product_id') || queryText('production_task_id')));

  const list = useListPage<FinishedRecord, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      const pending = status === 'PENDING';
      const { items, total } = await fetchFinishedRecords({
        q: filters.q,
        warehouse_id: filters.warehouse_id || undefined,
        zone_id: filters.zone_id || undefined,
        source: filters.source,
        exclude_sample: true,
        status,
        warehouse_history: pending ? undefined : true,
        group_pending: pending || undefined,
        group_by_submission: pending ? undefined : true,
        page,
        page_size: pageSize,
        ...Object.fromEntries(scopeKeys.map(key => [key, queryText(key) || undefined]))
      });
      return { data: items, meta: { total, total_pages: Math.ceil(total / pageSize) } };
    },
    errorMessage: error => recordErrorMessage(error)
  });
  const { draft } = list;

  // 同一页签里换了计划或任务，按新打开处理。必须同步执行：useListPage 也监听地址栏，
  // 等它先执行会把旧筛选写回新地址
  watch(
    scope,
    () => {
      const filters = Object.keys(emptyFilters()).map(key => [key, queryText(key)]);
      Object.assign(draft, Object.fromEntries(filters));
      list.search();
    },
    { flush: 'sync' }
  );

  /** 只去掉来源限制，已填的筛选条件保留 */
  async function clearPlan() {
    const kept = Object.entries(route.query).filter(([key]) => !scopeKeys.includes(key));
    await router.replace({ query: Object.fromEntries(kept) });
  }

  const options = ref<MaterialReceivingOptions>({ warehouses: [], zones: [] });
  const optionsError = ref('');
  const zones = computed(() =>
    options.value.zones.filter(zone => !draft.warehouse_id || zone.warehouse === draft.warehouse_id)
  );
  async function loadOptions() {
    try {
      options.value = await fetchFinishedGoodsFilterOptions();
      optionsError.value = '';
    } catch (error) {
      optionsError.value = recordErrorMessage(error);
    }
  }
  function changeWarehouse() {
    draft.zone_id = '';
    return list.search();
  }

  return { ...list, scope, scoped, clearPlan, options, optionsError, zones, loadOptions, changeWarehouse };
}
