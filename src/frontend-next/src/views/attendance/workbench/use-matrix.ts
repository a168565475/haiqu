import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import * as api from '@/api/attendance';
import { onPageReturn } from '@/composables/usePageActive';
import { useAuthStore } from '@/stores/auth';
import type { WorkbenchMatrixData } from '@/types/attendance';
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments';
import { currentMonth, validMonth } from '../attendancePresentation';
import { detailRowsOf, eventRowsOf, monthColumns } from './month-view';

/** 考勤月表的权限、筛选和数据；只认最后一次查询的结果 */
export function useMatrix() {
  const auth = useAuthStore();
  const permitted = computed(() => auth.hasPermission('attendance.view_attendance'));
  const forbidden = ref(false);
  const canView = computed(() => permitted.value && !forbidden.value);
  const canWrite = computed(() => permitted.value && auth.hasPermission('attendance.sync_attendance'));
  const canSchedule = computed(() => permitted.value && auth.hasPermission('attendance.manage_schedule'));
  const canSeePay = computed(() => canView.value && Boolean(auth.user?.is_superuser));

  const month = ref(currentMonth());
  const isPastMonth = computed(() => month.value < currentMonth());
  const department = ref('all');
  const keyword = ref('');
  const appliedSearch = ref('');
  const onlyAbnormal = ref(false);
  const includeEmpty = ref(false);
  const factoryOnly = ref(false);

  const matrix = shallowRef<WorkbenchMatrixData | null>(null);
  const loading = ref(false);
  const errorMessage = ref('');
  let requestSeq = 0;
  let controller: AbortController | undefined;
  let disposed = false;

  const hasFilters = computed(() => Boolean(department.value !== 'all' || appliedSearch.value || onlyAbnormal.value));
  const query = computed(() => ({
    month: month.value,
    ...(appliedSearch.value ? { search: appliedSearch.value } : {}),
    ...(onlyAbnormal.value ? { only_abnormal: true } : {}),
    ...(includeEmpty.value ? { include_empty: true } : {}),
    factory_only: factoryOnly.value
  }));

  const roster = () => matrix.value?.employees ?? [];
  const { options: departmentOptions, visibleRows: departmentEmployees } = useEmployeeDepartments(
    () => matrix.value?.department_tree ?? [],
    roster,
    department,
    roster
  );
  // 纯计件排在最后，组内保留部门、车间和姓名顺序
  const visibleEmployees = computed(() => {
    const rows = departmentEmployees.value;
    return [...rows.filter(emp => emp.pay_type !== 'PIECE'), ...rows.filter(emp => emp.pay_type === 'PIECE')];
  });
  // 关键词或异常筛选可能让已选部门暂时没有结果，此时不扩大到别的部门
  const departmentLabel = ref('');
  watch(department, id => {
    departmentLabel.value = id === 'all' ? '' : (departmentOptions.value.find(item => item.id === id)?.label ?? '');
  });
  // 工资与异常统计沿用服务端的权限及计算口径
  const summary = computed(() =>
    department.value === 'all' ? matrix.value?.summary : matrix.value?.directory_summaries[department.value]
  );
  const dayColumns = computed(() =>
    monthColumns(matrix.value?.month || month.value, matrix.value?.days_in_month || 31, matrix.value?.rest_dates ?? [])
  );
  const detailRows = computed(() => detailRowsOf(visibleEmployees.value));
  const monthlyEventRows = computed(() => eventRowsOf(visibleEmployees.value));

  function showMatrix(data: WorkbenchMatrixData) {
    matrix.value = data;
    const filtered = appliedSearch.value || onlyAbnormal.value;
    if (!filtered && !departmentOptions.value.some(item => item.id === department.value)) department.value = 'all';
  }

  function showFailure(error: unknown) {
    matrix.value = null;
    const status = (error as { response?: { status?: number } })?.response?.status;
    if (status === 401 || status === 403) forbidden.value = true;
    else errorMessage.value = api.workbenchError(error);
  }

  async function loadMatrix() {
    if (disposed || !canView.value || !validMonth(month.value)) return;
    controller?.abort();
    controller = new AbortController();
    requestSeq += 1;
    const seq = requestSeq;
    const { signal } = controller;
    const outdated = () => disposed || signal.aborted || seq !== requestSeq;
    loading.value = true;
    errorMessage.value = '';
    try {
      const data = await api.getAttendanceMatrix(query.value, signal);
      if (!outdated()) showMatrix(data);
    } catch (error) {
      if (!outdated()) showFailure(error);
    } finally {
      if (seq === requestSeq) loading.value = false;
    }
  }

  function applySearch() {
    appliedSearch.value = keyword.value.trim();
    loadMatrix();
  }

  function resetFilters() {
    const willReload = onlyAbnormal.value || includeEmpty.value;
    department.value = 'all';
    keyword.value = '';
    appliedSearch.value = '';
    onlyAbnormal.value = false;
    includeEmpty.value = false;
    if (!willReload) loadMatrix();
  }

  watch(month, () => {
    matrix.value = null;
  });
  watch([month, onlyAbnormal, includeEmpty, factoryOnly], loadMatrix);
  watch(
    permitted,
    value => {
      forbidden.value = !value;
      if (value) {
        loadMatrix();
        return;
      }
      controller?.abort();
      matrix.value = null;
    },
    { immediate: true }
  );
  onPageReturn(loadMatrix);
  onBeforeUnmount(() => {
    disposed = true;
    controller?.abort();
  });

  return {
    canView,
    canWrite,
    canSchedule,
    canSeePay,
    month,
    isPastMonth,
    department,
    keyword,
    onlyAbnormal,
    includeEmpty,
    factoryOnly,
    matrix,
    loading,
    errorMessage,
    hasFilters,
    query,
    departmentOptions,
    visibleEmployees,
    departmentLabel,
    summary,
    dayColumns,
    detailRows,
    monthlyEventRows,
    loadMatrix,
    applySearch,
    resetFilters
  };
}

export type MatrixState = ReturnType<typeof useMatrix>;
