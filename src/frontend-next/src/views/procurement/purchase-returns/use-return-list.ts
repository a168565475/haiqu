import { computed, onBeforeUnmount, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { useRoute } from 'vue-router';
import { fetchPurchaseReturns, fetchReturnOptions } from '@/api/purchaseReturns';
import { useListPage } from '@/hooks/use-list-page';
import { apiErrorMessage } from '@/utils/api-error';
import type { PurchaseReturn, ReturnOptions, ReturnOrderStatus, ReturnQuery } from '@/types/purchaseReturn';

const emptyFilters = () => ({ q: '', supplier: '', status: '' });

/** 退货清单和供应商选项；从采购订单或入库单进来时只看那一张采购订单 */
export function useReturnList(purchaseScope: Ref<ReturnQuery['purchase_scope']>, canView: Ref<boolean>) {
  const route = useRoute();
  const purchaseOrderId = computed(() =>
    typeof route.query.purchase_order_id === 'string' ? route.query.purchase_order_id : ''
  );

  const list = useListPage<PurchaseReturn, ReturnType<typeof emptyFilters>>({
    filters: emptyFilters,
    ordering: '',
    async fetch({ filters, page, pageSize }) {
      const query: ReturnQuery = {
        q: filters.q || undefined,
        purchase_order_id: purchaseOrderId.value || undefined,
        supplier_id: filters.supplier || undefined,
        status: (filters.status || undefined) as ReturnOrderStatus | undefined,
        page,
        page_size: pageSize
      };
      if (purchaseScope.value) query.purchase_scope = purchaseScope.value;
      const { data, meta } = await fetchPurchaseReturns(query);
      return { data, meta: { total: meta.total, total_pages: Math.ceil(meta.total / pageSize) } };
    },
    errorMessage: error => apiErrorMessage(error, { fallback: '退货明细加载失败，请重试。' })
  });

  const options = ref<ReturnOptions>({ suppliers: [] });
  const optionsLoading = ref(false);
  const optionsError = ref('');
  let latestOptions = 0;

  async function loadOptions() {
    if (!canView.value) return;
    latestOptions += 1;
    const request = latestOptions;
    optionsLoading.value = true;
    optionsError.value = '';
    try {
      const result = await (purchaseScope.value ? fetchReturnOptions(purchaseScope.value) : fetchReturnOptions());
      if (request === latestOptions) options.value = result;
    } catch (error) {
      if (request !== latestOptions) return;
      optionsError.value = apiErrorMessage(error, { fallback: '供应商筛选选项加载失败，请刷新重试。' });
    } finally {
      if (request === latestOptions) optionsLoading.value = false;
    }
  }

  async function loadRows() {
    if (canView.value) await list.load();
  }

  // 同一个页签里换了采购订单或范围，按新打开处理，不沿用上一张单的筛选。
  // 必须同步执行：useListPage 也监听地址栏，等它先执行会把旧筛选写回新地址
  watch(
    [purchaseOrderId, purchaseScope],
    () => {
      if (!canView.value) return;
      list.reset();
      loadOptions();
    },
    { flush: 'sync' }
  );
  onBeforeUnmount(() => {
    latestOptions += 1;
  });

  return { ...list, purchaseOrderId, options, optionsLoading, optionsError, loadRows, loadOptions };
}
