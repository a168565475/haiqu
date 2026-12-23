import { computed } from 'vue';
import { useAuthStore } from '@/stores/auth';

/** 普通采购和包材采购分开授权；PMC 岗位的模块级查看权同时覆盖包材 */
export function useTrackingAccess() {
  const auth = useAuthStore();

  const canViewStandard = computed(
    () => auth.user?.is_superuser === true || auth.hasPermission('procurement.view_purchaseorder')
  );
  const canViewPackaging = computed(() => {
    if (auth.user?.is_superuser || auth.hasPermission('procurement.manage_packagingpurchase')) return true;
    if (!canViewStandard.value) return false;
    const access = auth.user?.effective_access;
    const pmc = new Set(access?.roles.filter(role => role.code === 'PMC').map(role => role.id));
    const sources = access?.actions['procurement.view_purchaseorder']?.sources ?? [];
    return sources.some(
      source => source.role_id && pmc.has(source.role_id) && (source.scope === 'MODULE' || source.scope === 'ALL')
    );
  });
  const canView = computed(() => canViewStandard.value || canViewPackaging.value);
  const canManagePolicy = computed(
    () => auth.user?.is_superuser === true || auth.managementCan('access_control.manage_notifications')
  );

  return { canViewStandard, canViewPackaging, canView, canManagePolicy };
}
