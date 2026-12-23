import { reactive, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import * as api from '@/api/attendance';
import type { WorkbenchDayAttachment, WorkbenchEmployeeRow } from '@/types/attendance';

export const MAX_ATTACHMENTS = 5;

export interface DayTarget {
  emp: WorkbenchEmployeeRow;
  ymd: string;
}

const blankDay = () => ({
  punch_in: '',
  punch_out: '',
  work_hours: null as number | null,
  status_override: '',
  fine_amount: 0 as number | null,
  fine_reason: '',
  advance_amount: 0 as number | null,
  advance_reason: '',
  remark: ''
});

/** 当天的修正、扣款、预支和凭证图。图片选好就上传，其余点保存才提交 */
export function useDayForm(
  open: Ref<boolean>,
  source: { target: () => DayTarget | null; canWrite: () => boolean; changed: () => void }
) {
  const form = reactive(blankDay());
  const attachments = ref<WorkbenchDayAttachment[]>([]);
  const saving = ref(false);
  const uploading = ref(false);
  const deletingId = ref('');
  const error = ref('');

  function fill() {
    const target = source.target();
    const override = target?.emp.cells[target.ymd]?.override;
    Object.assign(form, blankDay());
    attachments.value = [...(override?.attachments ?? [])];
    error.value = '';
    if (!override) return;
    form.punch_in = override.punch_in ?? '';
    form.punch_out = override.punch_out ?? '';
    form.work_hours = override.work_hours ?? null;
    form.status_override = override.status_override ?? '';
    form.fine_amount = override.fine_amount ?? 0;
    form.fine_reason = override.fine_reason ?? '';
    form.advance_amount = override.advance_amount ?? 0;
    form.advance_reason = override.advance_reason ?? '';
    form.remark = override.remark ?? '';
  }

  watch(
    open,
    shown => {
      if (shown) fill();
    },
    { immediate: true }
  );

  const dayKey = (target: DayTarget) => ({ user_id: target.emp.user_id, work_date: target.ymd });
  const showing = (target: DayTarget) => open.value && source.target() === target;

  async function uploadNext(target: DayTarget, files: File[], uploaded = 0): Promise<number> {
    const [file, ...rest] = files;
    if (!file) return uploaded;
    if (attachments.value.length >= MAX_ATTACHMENTS) {
      ElMessage.warning('单日最多上传 5 张凭证图片');
      return uploaded;
    }
    const created = await api.uploadAttendanceDayAttachment({ ...dayKey(target), file });
    if (showing(target)) attachments.value = [...attachments.value, created];
    return uploadNext(target, rest, uploaded + 1);
  }

  async function uploadFiles(files: File[]) {
    const target = source.target();
    if (!target || !files.length || !source.canWrite() || uploading.value) return;
    uploading.value = true;
    error.value = '';
    try {
      const uploaded = await uploadNext(target, files);
      if (uploaded > 0) ElMessage.success(`已上传 ${uploaded} 张凭证图片`);
    } catch (cause) {
      error.value = api.workbenchError(cause);
    } finally {
      uploading.value = false;
      source.changed();
    }
  }

  async function removeAttachment(item: WorkbenchDayAttachment) {
    if (!source.canWrite() || deletingId.value) return;
    deletingId.value = item.id;
    error.value = '';
    try {
      await api.deleteAttendanceDayAttachment(item.id);
      attachments.value = attachments.value.filter(attachment => attachment.id !== item.id);
      ElMessage.success('已删除凭证图片');
      source.changed();
    } catch (cause) {
      error.value = api.workbenchError(cause);
    } finally {
      deletingId.value = '';
    }
  }

  async function save(clear = false) {
    const target = source.target();
    if (!target || !source.canWrite() || saving.value) return;
    saving.value = true;
    error.value = '';
    try {
      await api.saveAttendanceDayOverride({
        ...dayKey(target),
        punch_in: form.punch_in.trim(),
        punch_out: form.punch_out.trim(),
        work_hours: form.work_hours,
        status_override: form.status_override,
        fine_amount: Number(form.fine_amount || 0),
        fine_reason: form.fine_reason.trim(),
        advance_amount: Number(form.advance_amount || 0),
        advance_reason: form.advance_reason.trim(),
        remark: form.remark.trim(),
        clear
      });
      ElMessage.success(clear ? '已恢复为企微原始记录' : '已保存当日处理与扣款设置');
      open.value = false;
      source.changed();
    } catch (cause) {
      error.value = api.workbenchError(cause);
    } finally {
      saving.value = false;
    }
  }

  /** 恢复默认会删掉当天补录的全部内容，先问清楚 */
  async function restoreDefault() {
    const target = source.target();
    if (!target || !source.canWrite() || saving.value) return;
    const confirmed = await ElMessageBox.confirm(
      `会清空「${target.emp.name}」${target.ymd} 手工填的打卡、工时、状态、扣款、预支、备注和凭证图，清空后找不回来。`,
      '确定恢复默认吗？',
      { type: 'warning', confirmButtonText: '清空，恢复默认', cancelButtonText: '取消' }
    ).catch(() => false);
    if (confirmed && showing(target)) await save(true);
  }

  return {
    form,
    attachments,
    saving,
    uploading,
    deletingId,
    error,
    uploadFiles,
    removeAttachment,
    save,
    restoreDefault
  };
}
