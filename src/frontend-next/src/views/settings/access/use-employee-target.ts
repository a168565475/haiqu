import type { Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import type { AccessData } from './use-access-data';
import type { AccessDialog } from './use-access-dialog';
import type { EmployeeList } from './use-employee-list';

interface Target {
  data: AccessData;
  list: EmployeeList;
  dialogs: AccessDialog;
  employeesOnly: boolean;
  employeesLoaded: Ref<boolean>;
}

const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** 其他页面带着员工编号过来时，定位到这个人并打开分配角色 */
export function useEmployeeTarget({ data, list, dialogs, employeesOnly, employeesLoaded }: Target) {
  const route = useRoute();
  const router = useRouter();
  let handledRoute = '';

  function showEmployee(employeeId: string) {
    const index = list.filteredEmployees.value.findIndex(employee => employee.id === employeeId.toLowerCase());
    const employee = list.filteredEmployees.value[index];
    if (!employee) {
      ElMessage.warning('未找到该员工，可能已归档或记录已变化，请核对员工与账号列表。');
      return;
    }
    list.employeePage.value = Math.floor(index / list.employeePageSize.value) + 1;
    if (employee.status !== 'ACTIVE') {
      ElMessage.warning('该员工当前非在职状态，不能分配角色。');
      return;
    }
    dialogs.open('assign', employee);
  }

  function locateEmployeeFromRoute() {
    const { permitted, loading, saving, error } = data;
    if (!permitted.value || !employeesLoaded.value || loading.value || saving.value || error.value) return;
    const { tab, employee_id: employeeId } = route.query;
    const key = JSON.stringify([tab, employeeId]);
    if (key === handledRoute) return;
    handledRoute = key;
    if (tab !== 'employees' && employeeId === undefined) return;
    if (!employeesOnly) {
      router.replace({ path: '/employees', query: { ...route.query } });
      return;
    }
    if (employeeId === undefined) return;
    dialogs.close();
    list.clearFilters();
    // 员工目标只用一次，保存后的列表刷新和浏览器刷新都不重复打开分配窗口
    const { employee_id: _, ...query } = route.query;
    router.replace({ query: { ...query, tab: 'employees' } });
    if (typeof employeeId !== 'string' || !uuid.test(employeeId)) {
      ElMessage.warning('员工定位参数无效，请从员工管理重新进入。');
      return;
    }
    showEmployee(employeeId);
  }

  return { locateEmployeeFromRoute };
}
