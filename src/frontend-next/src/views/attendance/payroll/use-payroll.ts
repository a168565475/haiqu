import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import * as api from '@/api/attendance';
import { downloadBlob } from '@/utils/download';
import { useAuthStore } from '@/stores/auth';
import type { PayrollItemRow, PayrollMonthResponse } from '@/types/attendance';
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments';
import { currentMonth, validMonth } from '../attendancePresentation';
import { summarize } from './payroll-amounts';
import type { AmountKey } from './payroll-amounts';

type BatchStatus = PayrollMonthResponse['batch']['status'];

const statusLabels: Record<BatchStatus, string> = {
  DRAFT: '解锁退回草稿',
  CONFIRMED: '核对确认并锁定',
  PAID: '标记为已发放'
};

function previousMonth() {
  const [year, month] = currentMonth().split('-').map(Number);
  if (!year || !month) return currentMonth();
  return month === 1 ? `${year - 1}-12` : `${year}-${String(month - 1).padStart(2, '0')}`;
}

type TaxChange = { reset_income_tax?: boolean; income_tax_amount?: number };
const hasTaxChange = (change: TaxChange) => Object.keys(change).length > 0;

/** 某个月的工资表：读取、改金额、重算、锁定、发放和导出 */
export function usePayroll() {
  const route = useRoute();
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('attendance.view_payroll'));
  const canManage = computed(() => auth.hasPermission('attendance.manage_payroll'));

  const linkedMonth = route.query.month;
  const month = ref(typeof linkedMonth === 'string' && validMonth(linkedMonth) ? linkedMonth : previousMonth());
  const isPastMonth = computed(() => month.value < currentMonth());
  const department = ref('all');
  const keyword = ref('');
  const appliedSearch = ref('');

  const data = ref<PayrollMonthResponse | null>(null);
  const loading = ref(false);
  const loadError = ref('');
  const generating = ref(false);
  const exporting = ref(false);
  const runningSaves = new Map<string, Promise<void>>();
  const queuedSaves = new Map<string, TaxChange>();
  const statusBusy = ref(false);
  const payDate = ref('');
  const payDateChanged = computed(() => Boolean(data.value?.exists && payDate.value !== data.value.batch.pay_date));
  const isLocked = computed(() => data.value?.batch.status !== 'DRAFT');
  const editable = computed(() => canManage.value && !isLocked.value);

  const allItems = computed(() => data.value?.items ?? []);
  const matchingItems = computed(() => {
    const text = appliedSearch.value.trim().toLowerCase();
    if (!text) return allItems.value;
    return allItems.value.filter(item =>
      `${item.employee_name} ${item.department_name} ${item.workshop_name || ''}`.toLowerCase().includes(text)
    );
  });
  const {
    options: departmentOptions,
    activeLabel,
    visibleRows: visibleItems
  } = useEmployeeDepartments(
    () => data.value?.department_tree ?? [],
    () => matchingItems.value,
    department,
    () => allItems.value
  );
  watch(departmentOptions, options => {
    if (!options.some(option => option.id === department.value)) department.value = 'all';
  });
  const displaySummary = computed(() => summarize(visibleItems.value));

  async function loadPayroll() {
    if (!canView.value || !validMonth(month.value)) return;
    const requestedMonth = month.value;
    loading.value = true;
    loadError.value = '';
    try {
      const result = await api.getPayrollMonth({ month: requestedMonth });
      if (requestedMonth !== month.value) return;
      data.value = result;
      payDate.value = result.batch.pay_date;
    } catch (error) {
      if (requestedMonth !== month.value) return;
      // 已有工资表时保留在页面上，只提示刷新失败
      if (data.value) ElMessage.error(api.workbenchError(error));
      else loadError.value = api.workbenchError(error);
    } finally {
      if (requestedMonth === month.value) loading.value = false;
    }
  }

  function applySearch() {
    appliedSearch.value = keyword.value.trim();
  }

  function resetSearch() {
    keyword.value = '';
    applySearch();
  }

  async function generateOrRefresh() {
    if (!editable.value || generating.value || loading.value || !payDate.value) return;
    generating.value = true;
    try {
      const result = await api.generatePayrollMonth({ month: month.value, pay_date: payDate.value });
      ElMessage.success(
        `已生成/刷新 ${result.month} 工资表（新增 ${result.created} 人，更新 ${result.updated} 人，已手填的计件/奖金/罚款已保留）`
      );
      await loadPayroll();
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    } finally {
      generating.value = false;
    }
  }

  async function sendRow(item: PayrollItemRow, extra: TaxChange) {
    try {
      const updated = await api.updatePayrollItem(item.id, {
        pay_type: item.pay_type,
        base_salary: Number(item.base_salary || 0),
        piece_work_amount: Number(item.piece_work_amount || 0),
        bonus_amount: Number(item.bonus_amount || 0),
        overtime_amount: Number(item.overtime_amount || 0),
        full_attendance_bonus: Number(item.full_attendance_bonus || 0),
        attendance_deduction: Number(item.attendance_deduction || 0),
        fine_amount: Number(item.fine_amount || 0),
        social_security_amount: Number(item.social_security_amount || 0),
        post_tax_deduction: Number(item.post_tax_deduction || 0),
        remark: item.remark,
        ...extra
      });
      // 保存期间又改过的，等下一次保存回来再更新，免得旧结果盖掉新填的数
      if (!queuedSaves.has(item.id)) Object.assign(item, updated);
    } catch (error) {
      // 后面还有一次整行保存时，把没存上的个税改动一起带过去
      const queued = queuedSaves.get(item.id);
      if (queued) queuedSaves.set(item.id, hasTaxChange(queued) ? queued : extra);
      ElMessage.error(`${item.employee_name}：${api.workbenchError(error)}`);
    }
  }

  async function drainRow(item: PayrollItemRow, extra: TaxChange) {
    await sendRow(item, extra);
    const queued = queuedSaves.get(item.id);
    if (!queued) return;
    queuedSaves.delete(item.id);
    await drainRow(item, queued);
  }

  /** 同一个人一次只发一个请求；保存期间再改的排到后面，不丢 */
  async function saveRow(item: PayrollItemRow, extra: TaxChange = {}) {
    if (!editable.value) return;
    const running = runningSaves.get(item.id);
    if (running) {
      const queued = queuedSaves.get(item.id) ?? {};
      queuedSaves.set(item.id, hasTaxChange(extra) ? extra : queued);
      await running;
      return;
    }
    const saving = drainRow(item, extra).finally(() => runningSaves.delete(item.id));
    runningSaves.set(item.id, saving);
    await saving;
  }

  /** 个税单独带上金额，后端据此记为手填，其余字段不会把自动税额变成手填 */
  async function changeAmount(item: PayrollItemRow, key: AmountKey, value: number) {
    item[key] = value;
    await saveRow(item, key === 'income_tax_amount' ? { income_tax_amount: Number(value ?? 0) } : {});
  }

  const editedRemarks = new Set<string>();

  function editRemark(item: PayrollItemRow, value: string) {
    item.remark = value;
    editedRemarks.add(item.id);
  }

  /** 点进备注没改就离开，不提交 */
  async function saveRemark(item: PayrollItemRow) {
    if (editedRemarks.delete(item.id)) await saveRow(item);
  }

  async function changeStatus(target: BatchStatus) {
    if (!canManage.value || statusBusy.value) return;
    const label = statusLabels[target];
    const confirmed = await ElMessageBox.confirm(`确认将 ${month.value} 工资表「${label}」吗？`, '操作确认', {
      type: 'warning'
    }).catch(() => false);
    if (!confirmed) return;
    statusBusy.value = true;
    try {
      // 刚改的金额先存完再换状态，锁定后就存不进去了
      await Promise.all(runningSaves.values());
      await api.updatePayrollBatchStatus({ month: month.value, status: target });
      ElMessage.success(`已${label}`);
      await loadPayroll();
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    } finally {
      statusBusy.value = false;
    }
  }

  async function exportExcel() {
    if (exporting.value || payDateChanged.value || !visibleItems.value.length) return;
    const exportedMonth = month.value;
    exporting.value = true;
    try {
      const blob = await api.exportPayrollExcelBlob({
        directory: department.value,
        month: exportedMonth,
        ...(appliedSearch.value ? { search: appliedSearch.value } : {})
      });
      downloadBlob(blob, `工厂月度工资表-${exportedMonth}.xlsx`);
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    } finally {
      exporting.value = false;
    }
  }

  watch(
    month,
    () => {
      data.value = null;
      payDate.value = '';
      loadPayroll();
    },
    { immediate: true }
  );

  return {
    canView,
    canManage,
    editable,
    month,
    isPastMonth,
    department,
    keyword,
    appliedSearch,
    data,
    loading,
    loadError,
    generating,
    exporting,
    statusBusy,
    payDate,
    payDateChanged,
    isLocked,
    departmentOptions,
    activeLabel,
    visibleItems,
    displaySummary,
    loadPayroll,
    applySearch,
    resetSearch,
    generateOrRefresh,
    saveRow,
    editRemark,
    saveRemark,
    changeAmount,
    changeStatus,
    exportExcel
  };
}
