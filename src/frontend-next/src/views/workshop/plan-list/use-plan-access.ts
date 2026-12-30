import { computed } from 'vue';
import { useAuthStore } from '@/stores/auth';

/** 作业计划各入口的权限；需要几项权限的入口缺一项就不显示 */
export function usePlanAccess() {
  const auth = useAuthStore();
  const allowed = (...permissions: string[]) =>
    computed(() => Boolean(auth.user?.is_superuser) || permissions.every(code => auth.hasPermission(code)));

  return {
    canReceiveFinished: computed(() => auth.hasPermission('inventory.add_finishedgoodsreceipt')),
    canReceiveSemi: allowed('inventory.add_internalsemifinishedreceipt', 'inventory.view_internalsemifinishedreceipt'),
    canDeleteSemi: allowed('inventory.delete_internalsemifinishedreceipt'),
    canDeleteFinished: allowed('inventory.delete_finishedgoodsreceipt'),
    canViewMetalProcessing: allowed('material_issues.view_metalprocessingsource'),
    canViewMaterialIssue: allowed('material_issues.view_materialissue'),
    canCreateMaterialIssue: allowed('material_issues.add_materialissue', 'material_issues.view_materialissue'),
    canManageWageScheme: allowed('workshop_reporting.view_wagescheme'),
    canCreateWageScheme: allowed(
      'workshop_reporting.add_wagescheme',
      'workshop_reporting.view_wagescheme',
      'workshop_reporting.submit_wagescheme'
    ),
    canCreateWorkReport: allowed('workshop_reporting.add_workreport', 'workshop_reporting.view_workreport'),
    canViewEmployees: allowed('workshop_config.view_workshopemployee'),
    canViewWorkReport: allowed('workshop_reporting.view_workreport')
  };
}

export type PlanAccess = ReturnType<typeof usePlanAccess>;
