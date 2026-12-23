import { computed, toValue } from 'vue';
import type { MaybeRefOrGetter } from 'vue';
import { useAuthStore } from '@/stores/auth';

/** 包材采购只看一个包材权限；普通采购按查看、新增、删除分别判断 */
export function usePurchaseAccess(packaging: MaybeRefOrGetter<boolean> = false) {
  const auth = useAuthStore();
  const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);
  const canInScope = (permission: string) =>
    can(toValue(packaging) ? 'procurement.manage_packagingpurchase' : permission);

  return {
    canView: computed(() => canInScope('procurement.view_purchaseorder')),
    canAdd: computed(() => canInScope('procurement.add_purchaseorder')),
    canDelete: computed(() => canInScope('procurement.delete_purchaseorder')),
    canSubmit: computed(() => can('procurement.submit_purchaseorder')),
    canEdit: computed(() => auth.moduleCan('procurement.change_purchaseorder', 'procurement.add_purchaseorder')),
    canComplete: computed(() =>
      auth.moduleCan('access_control.complete_purchaseorder', 'procurement.submit_purchaseorder')
    )
  };
}
