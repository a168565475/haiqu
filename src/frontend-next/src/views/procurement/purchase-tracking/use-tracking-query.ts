import { computed } from 'vue';
import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { LocationQueryRaw } from 'vue-router';
import type { PurchaseTrackingQuery, PurchaseTrackingTab } from '@/types/purchaseTracking';
import { riskOptions } from './risk-options';

function positiveInteger(value: string, fallback: number, max = Number.MAX_SAFE_INTEGER): number {
  return /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= max ? Number(value) : fallback;
}

/**
 * 筛选、分页和定位全部以地址栏为准。
 *
 * 没有用 useListPage：消息和工作台的链接带 row_key、include_history=true、purchase_scope 等参数，
 * 选了筛选要立即生效并清掉定位，这些规则与通用列表不同。
 */
export function useTrackingQuery(access: { canViewStandard: Ref<boolean>; canViewPackaging: Ref<boolean> }) {
  const route = useRoute();
  const router = useRouter();

  function queryText(key: string): string {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  }

  // 采购跟踪和采购提醒是两个菜单；旧的 tab 参数只用于兼容历史站内消息链接
  const mode = computed<PurchaseTrackingTab>(() =>
    route.name === 'purchase-alerts' || queryText('tab') === 'coverage' ? 'coverage' : 'arrival'
  );
  const purchaseScope = computed<PurchaseTrackingQuery['purchase_scope']>(() => {
    const scope = queryText('purchase_scope');
    if (scope === 'PACKAGING' || scope === 'STANDARD' || scope === 'ALL') return scope;
    return !access.canViewStandard.value && access.canViewPackaging.value ? 'PACKAGING' : undefined;
  });
  const taskId = computed(() => queryText('production_task_id'));
  const rowKey = computed(() => queryText('row_key'));
  const risk = computed(() => riskOptions[mode.value].find(item => item.value === queryText('risk'))?.value ?? '');
  const includeHistory = computed(() => ['true', '1'].includes(queryText('include_history')) || risk.value === 'ENDED');
  const currentPage = computed(() => positiveInteger(queryText('page'), 1));
  const pageSize = computed(() => positiveInteger(queryText('page_size'), 20, 100));
  const hasFilter = computed(() => Boolean(taskId.value || risk.value || rowKey.value || includeHistory.value));

  const query = computed<PurchaseTrackingQuery>(() => ({
    page: currentPage.value,
    page_size: pageSize.value,
    ...(purchaseScope.value ? { purchase_scope: purchaseScope.value } : {}),
    ...(taskId.value ? { production_task_id: taskId.value } : {}),
    ...(risk.value ? { risk: risk.value } : {}),
    ...(includeHistory.value ? { include_history: true } : {}),
    ...(rowKey.value ? { row_key: rowKey.value } : {})
  }));

  function updateQuery(changes: LocationQueryRaw) {
    const next = Object.entries({ ...route.query, ...changes, tab: undefined }).filter(([, value]) => value);
    const name = mode.value === 'coverage' ? 'purchase-alerts' : 'purchase-tracking';
    router.push({ name, query: Object.fromEntries(next) });
  }

  /** 换了筛选条件就回到第一页，并取消消息带来的定位 */
  const filterBy = (changes: LocationQueryRaw) => updateQuery({ ...changes, row_key: undefined, page: undefined });

  return {
    mode,
    purchaseScope,
    taskId,
    rowKey,
    risk,
    includeHistory,
    currentPage,
    pageSize,
    hasFilter,
    query,
    filterTask: (value: string | undefined) => filterBy({ production_task_id: value }),
    filterScope: (value: PurchaseTrackingQuery['purchase_scope']) => filterBy({ purchase_scope: value }),
    filterRisk: (value: string | undefined) => filterBy({ risk: value }),
    filterHistory: (value: boolean) => filterBy({ include_history: value ? 'true' : undefined }),
    resetFilters: () => filterBy({ production_task_id: undefined, risk: undefined, include_history: undefined }),
    clearLocation: () => filterBy({}),
    changePage(value: number) {
      if (value !== currentPage.value) updateQuery({ page: String(value) });
    },
    changePageSize(value: number) {
      if (value !== pageSize.value) updateQuery({ page_size: String(value), page: undefined });
    }
  };
}
