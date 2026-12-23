import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseReturn, ReturnQuery } from '@/types/purchaseReturn';

/** 退货记录的权限和数据范围。仓库侧的 purchase-returns 路由只跟踪，不能推进退货 */
export function useReturnAccess() {
  const auth = useAuthStore();
  const route = useRoute();

  const isProcurementView = computed(() => route.name === 'purchase-return-records');
  const canHandlePackaging = computed(
    () => auth.user?.is_superuser === true || auth.hasPermission('procurement.manage_packagingpurchase')
  );
  const purchaseScope = computed<ReturnQuery['purchase_scope']>(() => {
    if (!isProcurementView.value || route.query.from === 'inbound') return undefined;
    if (route.query.purchase_scope === 'PACKAGING') return 'PACKAGING';
    const packagingOnly =
      canHandlePackaging.value && !auth.user?.is_superuser && !auth.hasPermission('procurement.view_purchaseorder');
    return packagingOnly ? 'PACKAGING' : 'STANDARD';
  });
  const canView = computed(
    () =>
      auth.user?.is_superuser === true ||
      canHandlePackaging.value ||
      auth.hasPermission('procurement.view_purchaseorder') ||
      auth.hasPermission('inventory.receive_material') ||
      auth.hasPermission('inventory.quality_confirm_material')
  );

  function canAdvance(row: PurchaseReturn): boolean {
    if (!isProcurementView.value) return false;
    if (row.purchase_scope === 'PACKAGING') return canHandlePackaging.value;
    const permission =
      row.status === 'QUALITY_GENERATED'
        ? 'access_control.confirm_purchasereturn'
        : 'access_control.complete_purchasereturn';
    return auth.moduleCan(permission, 'procurement.submit_purchaseorder');
  }

  return { isProcurementView, purchaseScope, canView, canAdvance };
}
