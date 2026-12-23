import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import * as api from '@/api/access';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import type { AccessAudit, AccessEmployee, DeletionItem, DeletionKind } from '@/types/access';
import { useAuthStore } from '@/stores/auth';
import { resourceScopes } from './access-text';
import { useAccessData } from './use-access-data';
import { useAccessDialog } from './use-access-dialog';
import { useAccessText } from './use-access-text';
import { useEmployeeList } from './use-employee-list';
import { useEmployeeTarget } from './use-employee-target';
import { useRoleGrants } from './use-role-grants';

type TabId = 'roles' | 'teams' | 'history';

/** 权限管理和员工列表共用一套资料与窗口；employeesOnly 时只显示员工 */
export function useAccessPage(employeesOnly: boolean, employeeDepartment: Ref<string>) {
  const auth = useAuthStore();
  const route = useRoute();
  const router = useRouter();
  const data = useAccessData();
  const { permitted, canManageAccess, canManageAccounts, canManageOrganization, loading, saving, error } = data;
  const text = useAccessText(data);
  const roleGrants = useRoleGrants(data, text);
  const { dirty } = roleGrants;
  const reload = () => load(true);
  const list = useEmployeeList(data, employeeDepartment, reload);

  const teamId = ref('');
  const team = computed(() => data.teams.value.find(item => item.id === teamId.value));
  const teamMembers = computed(() =>
    data.employees.value.filter(employee => team.value?.member_ids.includes(employee.id))
  );
  const dialogs = useAccessDialog({ data, text, roleGrants, team, teamId, reload });

  const tab = ref<TabId>('roles');
  const tabs = computed(() => [
    { id: 'roles' as TabId, name: '角色与权限' },
    ...(canManageAccess.value
      ? [
          { id: 'teams' as TabId, name: '销售团队' },
          { id: 'history' as TabId, name: '授权记录' }
        ]
      : [])
  ]);
  const logs = ref<AccessAudit[]>([]);
  const auditPage = ref(1);
  const auditPages = ref(1);

  const directoryOpen = ref(false);
  const fillDepartmentMode = ref(false);
  const mappingOpen = ref(false);
  const departmentMaintenance = ref(false);
  const departmentEmployee = ref<AccessEmployee>();
  const deleteKind = ref<DeletionKind>('employees');
  const deleteItems = ref<DeletionItem[]>([]);

  const employeesLoaded = ref(false);
  const { locateEmployeeFromRoute } = useEmployeeTarget({ data, list, dialogs, employeesOnly, employeesLoaded });
  let loadRequest = 0;

  async function loadHistory(page = 1) {
    const result = await api.getAudit(page);
    logs.value = result.data;
    auditPage.value = page;
    auditPages.value = Math.max(1, result.meta.total_pages);
  }

  async function changeAuditPage(page: number) {
    try {
      await loadHistory(page);
    } catch (cause) {
      error.value = api.accessError(cause);
    }
  }

  async function fetchAll() {
    const [roles, employees, teams, catalog, departments] = await Promise.all([
      api.getRoles(),
      api.getEmployees(),
      canManageAccess.value ? api.getTeams() : Promise.resolve([]),
      api.getCatalog(),
      api.getDepartments()
    ]);
    const needsResources = catalog.some(entry => entry.scopes.some(scope => resourceScopes.includes(scope)));
    const scopeOptions = needsResources ? await api.getScopeOptions() : { enabled: false, workshops: [], crafts: [] };
    return { roles, employees, teams, catalog, departments, scopeOptions };
  }

  /** 重新读取后，原来选中的部门、角色、员工还在就保留，不在了才回到默认 */
  function applyLoaded(loaded: Awaited<ReturnType<typeof fetchAll>>) {
    data.scopeOptions.value = loaded.scopeOptions;
    data.roles.value = loaded.roles;
    data.employees.value = loaded.employees;
    data.teams.value = loaded.teams;
    data.catalog.value = loaded.catalog;
    data.departments.value = loaded.departments;
    employeesLoaded.value = true;
    if (!list.departmentOptions.value.some(item => item.id === employeeDepartment.value)) {
      employeeDepartment.value = 'all';
    }
    list.selectedEmployees.value = list.selectedEmployees.value.filter(id =>
      loaded.employees.some(employee => employee.id === id)
    );
    const { departmentId } = roleGrants;
    const known = ['all', 'unclassified', ...loaded.departments.map(item => item.id)];
    if (!known.includes(departmentId.value)) departmentId.value = 'all';
    roleGrants.showVisibleRole();
    if (!loaded.teams.some(item => item.id === teamId.value)) teamId.value = loaded.teams[0]?.id || '';
  }

  async function load(refreshAuth = false) {
    if (!permitted.value) return;
    loadRequest += 1;
    const request = loadRequest;
    loading.value = true;
    error.value = '';
    try {
      const loaded = await fetchAll();
      if (request !== loadRequest) return;
      applyLoaded(loaded);
      if (tab.value === 'history') await loadHistory();
      if (refreshAuth) await auth.initialize(true);
    } catch (cause) {
      if (request === loadRequest) error.value = api.accessError(cause);
    } finally {
      if (request === loadRequest) loading.value = false;
    }
    if (request === loadRequest) locateEmployeeFromRoute();
  }

  async function changeTab(id: TabId) {
    if (saving.value || !tabs.value.some(item => item.id === id) || !roleGrants.allowSwitch()) return;
    tab.value = id;
    if (id !== 'history') return;
    loading.value = true;
    await changeAuditPage(1);
    loading.value = false;
  }

  function requestDeletion(kind: DeletionKind, items: DeletionItem[]) {
    deleteKind.value = kind;
    deleteItems.value = items.map(({ id, etag }) => ({ id, etag }));
  }

  async function deleted(selfDeleted: boolean) {
    list.selectedEmployees.value = [];
    deleteItems.value = [];
    if (selfDeleted) {
      await auth.initialize(true);
      await router.replace('/login');
      return;
    }
    await load(true);
  }

  function readEmployees(fill = true) {
    fillDepartmentMode.value = fill;
    directoryOpen.value = true;
  }

  watch(
    () => [route.query.tab, route.query.employee_id],
    () => {
      if (route.query.employee_id === undefined) {
        locateEmployeeFromRoute();
        return;
      }
      // 换了人就先关掉上一个人的窗口，读取期间不会误存到上一个人
      if (dialogs.dialog.value === 'assign') {
        dialogs.close();
        dialogs.subject.value = undefined;
      }
      load();
    }
  );
  watch(permitted, allowed => {
    if (allowed) {
      load();
      return;
    }
    loadRequest += 1;
    employeesLoaded.value = false;
    loading.value = false;
    data.clear();
    roleGrants.grants.value = [];
    list.selectedEmployees.value = [];
    dialogs.discard();
    deleteItems.value = [];
    directoryOpen.value = false;
    mappingOpen.value = false;
    departmentEmployee.value = undefined;
  });
  watch(canManageAccounts, allowed => {
    if (allowed) return;
    directoryOpen.value = false;
    list.selectedEmployees.value = [];
    if (deleteKind.value === 'employees') deleteItems.value = [];
  });
  watch(canManageAccess, allowed => {
    if (!allowed && deleteKind.value === 'roles') deleteItems.value = [];
  });
  watch(canManageOrganization, allowed => {
    if (allowed) return;
    mappingOpen.value = false;
    departmentEmployee.value = undefined;
    departmentMaintenance.value = false;
  });

  const editingDialogOpen = computed(() => {
    const { dialog } = dialogs;
    return [
      dialog.value && dialog.value !== 'effective' && dialog.value !== 'audit',
      departmentMaintenance.value,
      directoryOpen.value,
      mappingOpen.value,
      deleteItems.value.length,
      departmentEmployee.value
    ].some(Boolean);
  });

  function canClose() {
    if (dirty.value || saving.value) {
      ElMessage.warning('请先保存或撤销当前修改。');
      return false;
    }
    if (editingDialogOpen.value) {
      ElMessage.warning('请先完成或关闭当前编辑窗口。');
      return false;
    }
    return true;
  }

  useUnsavedChanges(() => dirty.value || saving.value || editingDialogOpen.value);
  onBeforeRouteUpdate(() => {
    if (!dirty.value && !saving.value) return true;
    ElMessage.warning('请先保存或撤销当前修改。');
    return false;
  });
  onMounted(load);
  onBeforeUnmount(() => {
    loadRequest += 1;
    dialogs.discard();
  });

  return {
    data,
    text,
    roleGrants,
    list,
    dialogs,
    teamId,
    team,
    teamMembers,
    tab,
    tabs,
    logs,
    auditPage,
    auditPages,
    changeAuditPage,
    directoryOpen,
    fillDepartmentMode,
    mappingOpen,
    departmentMaintenance,
    departmentEmployee,
    deleteKind,
    deleteItems,
    load,
    changeTab,
    requestDeletion,
    deleted,
    readEmployees,
    canClose
  };
}

export type AccessPage = ReturnType<typeof useAccessPage>;
