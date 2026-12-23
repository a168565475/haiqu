import { computed, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import * as api from '@/api/access';
import type { AccessEmployee } from '@/types/access';
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments';
import type { AccessData } from './use-access-data';

function matchesAccount(employee: AccessEmployee, filter: string) {
  if (filter === 'all') return true;
  if (filter === 'none') return !employee.username;
  if (filter === 'active') return Boolean(employee.account_active);
  return Boolean(employee.username) && !employee.account_active;
}

function matchesWecomDepartment(employee: AccessEmployee, filter: string) {
  if (filter === 'all') return true;
  if (filter === 'none') return employee.wecom_departments?.length === 0;
  return Boolean(employee.wecom_departments?.some(department => String(department.id) === filter));
}

function matchesRole(employee: AccessEmployee, assignment: string, roleId: string) {
  if (assignment !== 'all' && employee.role_ids.length > 0 !== (assignment === 'assigned')) return false;
  return roleId === 'all' || employee.role_ids.includes(roleId);
}

function matchesText(employee: AccessEmployee, keyword: string) {
  const { display_name: name, employee_code: code, username, department, workshop_name: workshop } = employee;
  const content = `${name} ${code} ${username || ''} ${department} ${workshop || ''}`;
  return content.toLocaleLowerCase().includes(keyword.trim().toLocaleLowerCase());
}

/** 员工名单一次读完，搜索、筛选和翻页都在本地 */
export function useEmployeeList(data: AccessData, employeeDepartment: Ref<string>, reload: () => Promise<void>) {
  const { employees, roles, activeDepartments, canAdjustEmployees, canManageOrganization, canManageAccess } = data;
  const employeeQuery = ref('');
  const employeeFilter = ref('');
  const employeeStatus = ref('all');
  const accountFilter = ref('all');
  const employeeRoleFilter = ref('all');
  const employeeRoleIdFilter = ref('all');
  const wecomDepartmentFilter = ref('all');
  const employeePage = ref(1);
  const employeePageSize = ref(50);

  const matchingEmployees = computed(() =>
    employees.value.filter(
      employee =>
        matchesText(employee, employeeFilter.value) &&
        (employeeStatus.value === 'all' || employee.status === employeeStatus.value) &&
        matchesRole(employee, employeeRoleFilter.value, employeeRoleIdFilter.value) &&
        matchesAccount(employee, accountFilter.value) &&
        matchesWecomDepartment(employee, wecomDepartmentFilter.value)
    )
  );
  const {
    options: departmentOptions,
    activeIds,
    activeLabel,
    visibleRows: filteredEmployees
  } = useEmployeeDepartments(
    () => activeDepartments.value,
    () => matchingEmployees.value,
    employeeDepartment,
    () => employees.value
  );
  const wecomDepartmentOptions = computed(() => {
    const options = new Map<string, string>();
    employees.value
      .flatMap(employee => employee.wecom_departments || [])
      .forEach(department => options.set(String(department.id), department.name || String(department.id)));
    return [...options].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
  });
  const employeeRoleOptions = computed(() =>
    roles.value.filter(
      role => employeeDepartment.value === 'all' || (role.department_id && activeIds.value?.has(role.department_id))
    )
  );

  const employeePages = computed(() => Math.max(1, Math.ceil(filteredEmployees.value.length / employeePageSize.value)));
  const employeeRows = computed(() => {
    const start = (employeePage.value - 1) * employeePageSize.value;
    return filteredEmployees.value.slice(start, start + employeePageSize.value);
  });

  function clearFilters() {
    employeeQuery.value = '';
    employeeFilter.value = '';
    accountFilter.value = 'all';
    employeeStatus.value = 'all';
    employeeDepartment.value = 'all';
    wecomDepartmentFilter.value = 'all';
    employeeRoleFilter.value = 'all';
    employeeRoleIdFilter.value = 'all';
    employeePage.value = 1;
  }

  function search() {
    employeeFilter.value = employeeQuery.value;
  }

  watch(employeeDepartment, () => {
    employeeRoleIdFilter.value = 'all';
  });
  // 同步回到第一页：定位员工时会先清筛选再跳页，晚一步会把页码又改回去
  watch(
    [
      employeeFilter,
      accountFilter,
      employeeStatus,
      employeeRoleFilter,
      employeeRoleIdFilter,
      employeeDepartment,
      wecomDepartmentFilter,
      employeePageSize
    ],
    () => {
      employeePage.value = 1;
    },
    { flush: 'sync' }
  );
  watch(employeePages, value => {
    employeePage.value = Math.min(employeePage.value, value);
  });

  const selectedEmployees = ref<string[]>([]);
  const batchDepartments = ref<string[]>([]);
  const batchRoles = ref<string[]>([]);
  const batchSaving = ref(false);
  const batchError = ref('');
  const batchEmployees = computed(() =>
    employees.value.filter(employee => selectedEmployees.value.includes(employee.id))
  );
  const batchRoleOptions = computed(() =>
    roles.value.filter(
      role => !role.archived && role.department_id && batchDepartments.value.includes(role.department_id)
    )
  );
  const pageSelected = computed(
    () =>
      employeeRows.value.length > 0 &&
      employeeRows.value.every(employee => selectedEmployees.value.includes(employee.id))
  );

  function selectPage(checked: boolean) {
    const ids = employeeRows.value.map(employee => employee.id);
    const others = selectedEmployees.value.filter(id => !ids.includes(id));
    selectedEmployees.value = checked ? [...others, ...ids] : others;
  }

  // 可选角色随部门变化，换了部门或换了人就重新选角色
  watch([batchDepartments, selectedEmployees], () => {
    batchRoles.value = [];
    batchError.value = '';
    if (!selectedEmployees.value.length && batchDepartments.value.length) batchDepartments.value = [];
  });
  watch(canManageOrganization, allowed => {
    if (!allowed) batchDepartments.value = [];
  });
  watch(canManageAccess, allowed => {
    if (!allowed) batchRoles.value = [];
  });

  async function adjustSelectedEmployees() {
    if (batchSaving.value || !batchEmployees.value.length || !canAdjustEmployees.value) return;
    batchSaving.value = true;
    batchError.value = '';
    try {
      const result = await api.adjustEmployees({
        items: batchEmployees.value.map(({ id, etag }) => ({ id, etag })),
        department_ids: [...batchDepartments.value],
        role_ids: [...batchRoles.value]
      });
      selectedEmployees.value = [];
      batchDepartments.value = [];
      batchRoles.value = [];
      ElMessage.success(`已调整 ${result.updated_count} 名员工`);
      await reload();
    } catch (error) {
      batchError.value = api.accessError(error);
    } finally {
      batchSaving.value = false;
    }
  }

  return {
    employeeDepartment,
    employeeQuery,
    employeeFilter,
    employeeStatus,
    accountFilter,
    employeeRoleFilter,
    employeeRoleIdFilter,
    wecomDepartmentFilter,
    employeePage,
    employeePageSize,
    departmentOptions,
    activeLabel,
    filteredEmployees,
    wecomDepartmentOptions,
    employeeRoleOptions,
    employeeRows,
    clearFilters,
    search,
    selectedEmployees,
    batchDepartments,
    batchRoles,
    batchSaving,
    batchError,
    batchEmployees,
    batchRoleOptions,
    pageSelected,
    selectPage,
    adjustSelectedEmployees
  };
}

export type EmployeeList = ReturnType<typeof useEmployeeList>;
