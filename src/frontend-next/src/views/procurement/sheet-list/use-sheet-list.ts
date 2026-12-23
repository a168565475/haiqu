import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ensureDefaultPurchaseSheets, fetchSupplierPurchaseSheets } from '@/api/purchaseOrders';
import { useListPage } from '@/hooks/use-list-page';
import type { ListResult, ListState } from '@/hooks/use-list-page';
import { useAuthStore } from '@/stores/auth';
import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';
import { sheetErrorMessage } from './sheet-display';

type NoFilters = Record<never, never>;

/** 采购表列表：范围由地址栏决定，可以是一张采购订单、一个采购需求或一次包材采购 */
export function useSheetList() {
  const auth = useAuthStore();
  const route = useRoute();
  const purchaseOrderId = computed(() => String(route.query.purchase_order_id || ''));
  const purchaseGroupId = computed(() => String(route.query.purchase_group_id || ''));
  const batchSessionId = computed(() => String(route.query.batch_session_id || ''));
  const packaging = computed(() => route.query.purchase_scope === 'PACKAGING');
  const canGenerate = computed(
    () =>
      auth.user?.is_superuser ||
      auth.moduleCan('access_control.generate_purchasesheets', 'procurement.add_purchaseorder')
  );

  const selected = ref<SupplierPurchaseSheet[]>([]);
  let loadSequence = 0;

  async function fetchSheets({
    page,
    pageSize
  }: ListState<NoFilters, string>): Promise<ListResult<SupplierPurchaseSheet>> {
    loadSequence += 1;
    const sequence = loadSequence;
    if (purchaseOrderId.value && canGenerate.value && !packaging.value) {
      await ensureDefaultPurchaseSheets(purchaseOrderId.value);
      // 等待期间又查询过，这次的结果不会被采用，不再请求
      if (sequence !== loadSequence) return { data: [], meta: { total: 0, total_pages: 0 } };
    }
    return fetchSupplierPurchaseSheets({
      page,
      page_size: pageSize,
      purchase_order_id: purchaseOrderId.value || undefined,
      ...(purchaseGroupId.value ? { purchase_group_id: purchaseGroupId.value } : {}),
      ...(packaging.value ? { purchase_scope: 'PACKAGING' as const } : {}),
      ...(batchSessionId.value ? { batch_session_id: batchSessionId.value } : {}),
      is_current: true
    });
  }

  const list = useListPage<SupplierPurchaseSheet, NoFilters>({
    filters: () => ({}),
    ordering: '',
    fetch: state => {
      selected.value = [];
      // 换一个数组，表格会清掉已勾选的行
      list.rows.value = [...list.rows.value];
      return fetchSheets(state);
    },
    errorMessage: error => sheetErrorMessage(error, '采购表加载失败。')
  });

  // 必须先于列表自身的地址栏监听把页码归 1，否则会带着旧页码去查新范围
  watch([purchaseOrderId, purchaseGroupId, packaging, batchSessionId], () => list.changePage(1), { flush: 'sync' });

  return { list, selected, packaging };
}
