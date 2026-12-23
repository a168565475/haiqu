import { computed, ref, shallowRef, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import * as api from '@/api/attendance';
import { useAuthStore } from '@/stores/auth';
import type { EmployeePayrollProfileListResponse, EmployeePayrollProfileRow, PayType } from '@/types/attendance';
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments';

export type ProfileScope = keyof EmployeePayrollProfileListResponse['counts'];

export interface DraftRow {
  is_factory_payroll: boolean;
  pay_type: PayType;
  base_salary: number;
  full_attendance_bonus: number | null;
  social_security_personal: number;
  special_additional_deduction: number;
  payroll_remark: string;
  dirty: boolean;
}

function draftOf(row: EmployeePayrollProfileRow): DraftRow {
  return {
    is_factory_payroll: row.in_factory,
    pay_type: row.pay_type,
    base_salary: row.base_salary,
    full_attendance_bonus: row.full_attendance_bonus,
    social_security_personal: row.social_security_personal,
    special_additional_deduction: row.special_additional_deduction ?? 0,
    payroll_remark: row.payroll_remark,
    dirty: false
  };
}

/** 提交内容。个人社保只有真的改了才带，避免覆盖社保方案刚同步的金额 */
function payloadOf(row: EmployeePayrollProfileRow, draft: DraftRow) {
  const social = draft.social_security_personal;
  const socialChanged = social !== null && social !== undefined && social !== row.social_security_personal;
  const bonus = draft.full_attendance_bonus;
  return {
    employee_id: row.employee_id,
    is_factory_payroll: draft.is_factory_payroll,
    pay_type: draft.pay_type,
    base_salary: Number(draft.base_salary || 0),
    full_attendance_bonus: bonus === null || bonus === undefined ? null : Number(bonus),
    ...(socialChanged ? { social_security_personal: social } : {}),
    special_additional_deduction: Number(draft.special_additional_deduction || 0),
    payroll_remark: draft.payroll_remark.trim()
  };
}

/** 薪资档案：读取、本地筛选、逐行草稿和批量保存 */
export function useProfiles() {
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('attendance.view_payroll'));
  const canManage = computed(() => auth.hasPermission('attendance.manage_payroll'));

  const scope = ref<ProfileScope>('factory');
  const department = ref('all');
  const keyword = ref('');
  const appliedSearch = ref('');
  const data = shallowRef<EmployeePayrollProfileListResponse | null>(null);
  const drafts = ref<Record<string, DraftRow>>({});
  const loading = ref(false);
  const saving = ref(false);
  let request = 0;

  const matchingRows = computed(() => {
    const rows = data.value?.rows ?? [];
    const query = appliedSearch.value.toLowerCase();
    if (!query) return rows;
    return rows.filter(row =>
      `${row.display_name} ${row.employee_code} ${row.department_name} ${row.workshop_name ?? ''}`
        .toLowerCase()
        .includes(query)
    );
  });
  const {
    options: departmentOptions,
    activeLabel,
    visibleRows
  } = useEmployeeDepartments(
    () => data.value?.department_tree ?? [],
    () => matchingRows.value,
    department,
    () => data.value?.rows ?? []
  );
  const dirtyCount = computed(() => Object.values(drafts.value).filter(draft => draft.dirty).length);

  async function loadProfiles() {
    request += 1;
    const current = request;
    loading.value = true;
    try {
      const result = await api.getEmployeePayrollProfiles({ scope: scope.value });
      if (current !== request) return;
      data.value = result;
      if (!departmentOptions.value.some(item => item.id === department.value)) department.value = 'all';
      drafts.value = Object.fromEntries(result.rows.map(row => [row.employee_id, draftOf(row)]));
    } catch (error) {
      if (current === request) ElMessage.error(api.workbenchError(error));
    } finally {
      if (current === request) loading.value = false;
    }
  }

  function edit(employeeId: string, change: Partial<DraftRow>) {
    const draft = drafts.value[employeeId];
    if (draft) Object.assign(draft, change, { dirty: true });
  }

  function applySearch() {
    appliedSearch.value = keyword.value.trim();
    if (!data.value && !loading.value) loadProfiles();
  }

  function resetSearch() {
    keyword.value = '';
    applySearch();
  }

  async function changeScope(next: ProfileScope) {
    if (next === scope.value) return;
    if (dirtyCount.value) {
      const leave = await ElMessageBox.confirm(
        `有 ${dirtyCount.value} 人的修改还没保存，切换后这些修改会丢掉。`,
        '修改还没保存',
        { type: 'warning', confirmButtonText: '不保存，切换', cancelButtonText: '留在这里' }
      ).catch(() => false);
      if (!leave) return;
    }
    scope.value = next;
  }

  async function saveAllDirty() {
    if (!canManage.value || saving.value) return;
    const items = (data.value?.rows ?? []).flatMap(row => {
      const draft = drafts.value[row.employee_id];
      return draft?.dirty ? [payloadOf(row, draft)] : [];
    });
    if (!items.length) {
      ElMessage.info('暂无修改需要保存');
      return;
    }
    saving.value = true;
    try {
      const result = await api.bulkSaveEmployeePayrollProfiles(items);
      ElMessage.success(`已保存 ${result.saved} 位员工的工厂薪资档案`);
      await loadProfiles();
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    } finally {
      saving.value = false;
    }
  }

  async function reinstateEmployee(row: EmployeePayrollProfileRow) {
    const confirmed = await ElMessageBox.confirm(
      `确认将「${row.display_name}」恢复为在职状态（并同步尝试启用企业微信账号）吗？`,
      '恢复在职',
      { type: 'info' }
    ).catch(() => false);
    if (!confirmed) return;
    try {
      const result = await api.updateEmployeeEmploymentStatus(row.employee_id, {
        action: 'REINSTATE',
        sync_to_wecom: true
      });
      const note = result.wecom_sync?.message ? `；${result.wecom_sync.message}` : '';
      ElMessage.success(`已恢复「${row.display_name}」为在职${note}`);
      await loadProfiles();
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    }
  }

  watch(
    [scope, canView],
    () => {
      if (canView.value) {
        loadProfiles();
        return;
      }
      request += 1;
      data.value = null;
      drafts.value = {};
    },
    { immediate: true }
  );

  return {
    canView,
    canManage,
    scope,
    department,
    keyword,
    appliedSearch,
    data,
    drafts,
    loading,
    saving,
    departmentOptions,
    activeLabel,
    visibleRows,
    dirtyCount,
    loadProfiles,
    edit,
    applySearch,
    resetSearch,
    changeScope,
    saveAllDirty,
    reinstateEmployee
  };
}
