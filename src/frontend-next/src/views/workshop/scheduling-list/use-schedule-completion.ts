import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { AxiosError } from 'axios';
import { completeSchedule, fetchScheduleCompletionPreview } from '@/api/productionScheduling';
import { useAuthStore } from '@/stores/auth';
import type {
  CompleteScheduleInput,
  CompleteScheduleResult,
  ProductionSchedule,
  ScheduleCompletionPreview
} from '@/types/productionScheduling';
import type { ScheduleProgress } from './use-schedule-progress';

const progressNames = { MATERIAL: '材料入库', METAL: '金工回货', SEWING: '车缝回货', ASSEMBLY: '成品入库' };
const progressKeys = Object.keys(progressNames) as Array<keyof typeof progressNames>;

/** 服务端明确拒绝时才能确定没有提交成功 */
const REJECTED = [400, 401, 403, 404, 409, 412, 428];

function completionErrorText(error: unknown) {
  const message = error instanceof AxiosError ? error.response?.data?.error?.message : '';
  return message || '完成订单失败，请稍后重试。';
}

/** 完成订单：核对门槛、读取最新预览、提交并显示结果 */
export function useScheduleCompletion(
  { progressBySchedule, progressLoadFailed }: ScheduleProgress,
  reload: () => Promise<void>
) {
  const auth = useAuthStore();
  const canFinish = computed(() =>
    auth.moduleCan('access_control.finish_productiontask', 'production_tasks.change_productiontask')
  );
  const preparingId = ref('');
  const completionVisible = ref(false);
  const completionSubmitting = ref(false);
  const completionPreview = ref<ScheduleCompletionPreview | null>(null);
  const completionResult = ref<CompleteScheduleResult | null>(null);
  const completionUncertain = ref(false);
  const completionError = ref('');

  function completionDisabledReason(row: ProductionSchedule) {
    if (!canFinish.value) return '当前账号没有完成生产任务的权限。';
    if (row.record_status !== 'ACTIVE') return '排产计划已作废。';
    if (row.source_current_status !== 'IN_PRODUCTION') {
      return `生产任务${row.source_current_status_display || '当前状态'}，仅生产中任务可完成。`;
    }
    if (progressLoadFailed.value) return '进度加载失败，请刷新后重试。';
    const progress = progressBySchedule.value[row.id];
    if (!progress) return '进度尚未加载完成。';
    const pending = progressKeys
      .filter(key => progress[key]?.percentage !== 100)
      .map(key => `${progressNames[key]} ${progress[key]?.display || '进度缺失'}`);
    return pending.length ? `以下进度未达到100%：${pending.join('、')}` : '';
  }

  function openPreview(row: ProductionSchedule, preview: ScheduleCompletionPreview) {
    progressBySchedule.value[row.id] = preview.progress;
    const reason = completionDisabledReason(row);
    if (reason) {
      ElMessage.warning(reason);
      return;
    }
    if (preview.task.status !== 'IN_PRODUCTION') {
      ElMessage.warning(`生产任务${preview.task.status_display}，仅生产中任务可完成。`);
      return;
    }
    if (!preview.schedule_etag || !preview.task.etag) {
      ElMessage.error('未取得排产或生产任务版本，请刷新后重试。');
      return;
    }
    completionPreview.value = preview;
    completionResult.value = null;
    completionUncertain.value = false;
    completionError.value = '';
    completionVisible.value = true;
  }

  async function completeRow(row: ProductionSchedule) {
    if (preparingId.value || completionSubmitting.value) return;
    const reason = completionDisabledReason(row);
    if (reason) {
      ElMessage.warning(reason);
      return;
    }
    preparingId.value = row.id;
    try {
      openPreview(row, await fetchScheduleCompletionPreview(row.id));
    } catch (error) {
      ElMessage.error(completionErrorText(error));
    } finally {
      preparingId.value = '';
    }
  }

  async function submitCompletion(input: string) {
    const preview = completionPreview.value;
    if (!preview || completionSubmitting.value || completionResult.value || completionUncertain.value) return;
    if (!canFinish.value || progressKeys.some(key => preview.progress[key]?.percentage !== 100)) {
      completionError.value = '完成权限或进度已变化，请刷新后重新核对。';
      return;
    }
    const reason = input.trim();
    if (!reason || reason.length > 500) {
      completionError.value = '请填写500字以内的完成说明。';
      return;
    }
    const payload: CompleteScheduleInput = { task_etag: preview.task.etag, reason };
    if (preview.sales_order.can_sync && preview.sales_order.etag) {
      payload.sales_order_etag = preview.sales_order.etag;
    }
    completionSubmitting.value = true;
    completionError.value = '';
    try {
      completionResult.value = await completeSchedule(preview.schedule_id, payload, preview.schedule_etag);
      await reload();
    } catch (error) {
      // 断网或代理异常时可能已提交，不能宣称回滚或允许直接重发
      const status = error instanceof AxiosError ? error.response?.status : undefined;
      completionUncertain.value = !status || !REJECTED.includes(status);
      completionError.value = completionUncertain.value
        ? '未收到状态更新确认，请关闭弹窗并刷新列表核实结果，避免重复提交。'
        : completionErrorText(error);
    } finally {
      completionSubmitting.value = false;
    }
  }

  return {
    preparingId,
    completionVisible,
    completionSubmitting,
    completionPreview,
    completionResult,
    completionUncertain,
    completionError,
    completionDisabledReason,
    completeRow,
    submitCompletion
  };
}
