import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchFinishedGoodsFilterOptions, fetchFinishedGoodsOutbounds } from '@/api/inventory';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { FinishedGoodsOutbound, MaterialReceivingOptions } from '@/types/inventory';
import { outboundSummary } from '../finishedOutboundSummary';

const emptyFilters = () => ({ q: '', warehouse_id: '' });
const scopeKeys = ['production_task_id', 'product_line_id', 'schedule_product_id'];
const errorMessage = (error: unknown) => apiErrorMessage(error, { fallback: '出库记录读取失败，请重试。' });

/** 一张出货单通常一行；历史跨任务的单据按任务分行，共用单号、日期和费用 */
export interface OutboundRow {
  id: string;
  document: FinishedGoodsOutbound;
  line: ReturnType<typeof outboundSummary>[number];
  /** 单据共用的单元格要合并的行数，非首行为 0 */
  span: number;
}

function documentRows(document: FinishedGoodsOutbound): OutboundRow[] {
  const lines = outboundSummary(document);
  return lines.map((line, index) => ({
    id: line?.id || document.id,
    document,
    line,
    span: index === 0 ? lines.length : 0
  }));
}

export function useOutboundRecords() {
  const route = useRoute();
  const router = useRouter();
  const queryText = (key: string) => {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  };
  const scope = computed(() => scopeKeys.map(queryText).join('|'));
  const scoped = computed(() => scopeKeys.some(queryText));

  const list = useListPage<FinishedGoodsOutbound, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      const { items, total } = await fetchFinishedGoodsOutbounds({
        ...Object.fromEntries(scopeKeys.map(key => [key, queryText(key) || undefined])),
        q: filters.q || undefined,
        warehouse_id: filters.warehouse_id || undefined,
        page,
        page_size: pageSize
      });
      return { data: items, meta: { total, total_pages: Math.ceil(total / pageSize) } };
    },
    errorMessage,
    refreshOnReturn: true
  });
  const { draft, state } = list;
  const rows = computed(() => list.rows.value.flatMap(documentRows));

  // 同一页签里换了任务或计划，按新打开处理。必须同步执行：useListPage 也监听地址栏，
  // 等它先执行会把旧筛选写回新地址
  watch(
    scope,
    () => {
      Object.assign(draft, { q: queryText('q'), warehouse_id: queryText('warehouse_id') });
      list.search();
    },
    { flush: 'sync' }
  );

  async function clearScope() {
    const kept = Object.entries(route.query).filter(([key]) => !scopeKeys.includes(key));
    await router.replace({ query: Object.fromEntries(kept) });
  }

  /** 带上当前筛选，从出货单返回时还是同一批记录 */
  function goDetail(id: string) {
    router.push({
      name: 'finished-goods-outbound-detail',
      params: { outboundId: id },
      query: {
        ...route.query,
        q: state.filters.q || undefined,
        warehouse_id: state.filters.warehouse_id || undefined
      }
    });
  }

  const options = ref<MaterialReceivingOptions>({ warehouses: [], zones: [] });
  const optionsError = ref('');
  async function loadOptions() {
    try {
      options.value = await fetchFinishedGoodsFilterOptions();
      optionsError.value = '';
    } catch (error) {
      optionsError.value = errorMessage(error);
    }
  }

  onMounted(() => {
    list.load();
    loadOptions();
  });

  return { ...list, rows, scoped, clearScope, options, optionsError, loadOptions, goDetail };
}
