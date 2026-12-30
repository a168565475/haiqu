import { computed, ref } from 'vue';
import type {
  AccessDepartment,
  AccessEmployee,
  AccessRole,
  CatalogEntry,
  SalesTeam,
  ScopeOptions
} from '@/types/access';
import { useAuthStore } from '@/stores/auth';
import { departmentTree } from '@/components/access/department-tree';

/** 权限页共用的资料和当前账号能做的事 */
export function useAccessData() {
  const auth = useAuthStore();
  const permitted = computed(() => auth.canReadAccessDirectory);
  const canManageAccess = computed(() => auth.managementCan('access_control.manage_access'));
  const canManageAccounts = computed(() => auth.managementCan('access_control.manage_accounts'));
  const canCreateAccount = computed(() => auth.user?.is_superuser === true && canManageAccounts.value);
  const canManageOrganization = computed(() => auth.managementCan('organizations.manage_organization'));
  const canAdjustEmployees = computed(() => canManageOrganization.value && canManageAccess.value);
  const canSelectEmployees = computed(
    () => canManageAccounts.value || canManageOrganization.value || canManageAccess.value
  );

  const roles = ref<AccessRole[]>([]);
  const employees = ref<AccessEmployee[]>([]);
  const teams = ref<SalesTeam[]>([]);
  const catalog = ref<CatalogEntry[]>([]);
  const departments = ref<AccessDepartment[]>([]);
  const scopeOptions = ref<ScopeOptions>({ enabled: false, workshops: [], crafts: [] });
  const loading = ref(false);
  const saving = ref(false);
  const error = ref('');
  /** 别人先改过了，必须重新加载才能继续保存 */
  const stale = ref(false);

  const catalogByCode = computed(() => Object.fromEntries(catalog.value.map(entry => [entry.code, entry])));
  const departmentList = computed(() => departmentTree(departments.value));
  const activeDepartments = computed(() => {
    const company = departments.value.filter(item => item.unit_code === 'HAIQU');
    return [...company, ...departmentList.value].filter(item => item.status === 'ACTIVE');
  });
  const activeEmployees = computed(() => employees.value.filter(employee => employee.status === 'ACTIVE'));
  const businessEmployees = computed(() => {
    const business = activeDepartments.value.find(item => item.unit_code === 'DEPT_BUSINESS');
    return business ? activeEmployees.value.filter(item => item.department_ids?.includes(business.id)) : [];
  });

  function departmentName(id: string | null) {
    if (!id) return '未分类';
    return departments.value.find(item => item.id === id)?.unit_name || '历史部门';
  }

  function roleNames(employee: AccessEmployee) {
    return roles.value.filter(role => employee.role_ids.includes(role.id)).map(role => role.display_name);
  }

  const teamName = (id: string | null) => teams.value.find(team => team.id === id)?.name || '未分组';

  function clear() {
    roles.value = [];
    employees.value = [];
    teams.value = [];
    catalog.value = [];
    departments.value = [];
  }

  return {
    permitted,
    canManageAccess,
    canManageAccounts,
    canCreateAccount,
    canManageOrganization,
    canAdjustEmployees,
    canSelectEmployees,
    roles,
    employees,
    teams,
    catalog,
    departments,
    scopeOptions,
    loading,
    saving,
    error,
    stale,
    catalogByCode,
    departmentList,
    activeDepartments,
    activeEmployees,
    businessEmployees,
    departmentName,
    roleNames,
    teamName,
    clear
  };
}

export type AccessData = ReturnType<typeof useAccessData>;
