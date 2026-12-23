import { computed, ref, watch } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import * as api from '@/api/attendance';
import { downloadBlob } from '@/utils/download';
import type { QuickSyncResult } from '@/types/attendance';
import type { MatrixState } from './use-matrix';

/** 同步企微考勤、提交或撤回给财务、导出 */
export function useMonthActions(state: MatrixState) {
  const { month, matrix, loading, canWrite, canView, isPastMonth, department, query, loadMatrix } = state;
  const syncing = ref(false);
  const submittingMonth = ref(false);
  const exporting = ref(false);
  const syncReceipt = ref<QuickSyncResult | null>(null);
  const syncEmployees = computed(() => canWrite.value && Boolean(matrix.value?.can_sync_employees));
  const canSubmit = computed(() => canWrite.value && isPastMonth.value && Boolean(matrix.value));

  watch([month, canView], () => {
    syncReceipt.value = null;
  });

  async function triggerQuickSync() {
    if (!canWrite.value || syncing.value || loading.value || matrix.value?.month !== month.value) return;
    syncing.value = true;
    syncReceipt.value = null;
    try {
      const result = await api.quickSyncAttendance({ month: month.value, sync_employees: syncEmployees.value });
      syncReceipt.value = result;
      const employees = result.employee_sync
        ? `，同步员工 ${result.employee_sync.total_directory_members} 人（新建 ${result.employee_sync.created_employees} 人）`
        : '';
      ElMessage.success(`同步完成：考勤 ${result.scanned_members} 人 / 打卡 ${result.raw_count} 条${employees}`);
      await loadMatrix();
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    } finally {
      syncing.value = false;
    }
  }

  async function confirmSubmission(isSubmit: boolean) {
    const text = isSubmit
      ? `确认 ${month.value} 考勤已核对无误并提交给财务吗？提交后将通过企业微信自动通知邵晓丽开始核算本月工资。`
      : `确认将 ${month.value} 考勤撤回重新核对吗？`;
    try {
      await ElMessageBox.confirm(text, isSubmit ? '提交考勤给财务' : '撤回考勤提交', {
        type: isSubmit ? 'info' : 'warning'
      });
      return true;
    } catch {
      return false;
    }
  }

  function announceSubmission(isSubmit: boolean, notified: string[]) {
    if (!isSubmit) ElMessage.success(`已撤回 ${month.value} 考勤提交，可继续修改`);
    else if (notified.length) ElMessage.success('考勤已提交给财务，已通过企微通知邵晓丽');
    else ElMessage.warning('考勤已提交给财务，企微通知未确认送达，请联系邵晓丽核对');
  }

  async function triggerMonthSubmission(action: 'SUBMIT' | 'RECALL') {
    const targetMonth = month.value;
    const current = () => month.value === targetMonth && matrix.value?.month === targetMonth;
    if (!canSubmit.value || submittingMonth.value || loading.value || !current() || !matrix.value?.has_data) return;
    const isSubmit = action === 'SUBMIT';
    if (!(await confirmSubmission(isSubmit)) || !current()) return;
    submittingMonth.value = true;
    try {
      const result = await api.submitAttendanceMonth({ month: targetMonth, action });
      announceSubmission(isSubmit, result.wecom_notified);
      await loadMatrix();
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    } finally {
      submittingMonth.value = false;
    }
  }

  async function exportExcel() {
    if (exporting.value || loading.value || matrix.value?.month !== month.value) return;
    const params = department.value === 'all' ? query.value : { ...query.value, directory: department.value };
    exporting.value = true;
    try {
      downloadBlob(await api.exportAttendanceMatrixBlob(params), `考勤月表-${params.month}.xlsx`);
    } catch (error) {
      ElMessage.error(api.workbenchError(error));
    } finally {
      exporting.value = false;
    }
  }

  return {
    syncing,
    submittingMonth,
    exporting,
    syncReceipt,
    syncEmployees,
    canSubmit,
    triggerQuickSync,
    triggerMonthSubmission,
    exportExcel
  };
}
