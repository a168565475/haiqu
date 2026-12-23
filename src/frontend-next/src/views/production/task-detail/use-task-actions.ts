import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  cancelProductionTask,
  finishProductionTask,
  holdProductionTask,
  submitProductionTask,
  transitionProductionTask
} from '@/api/productionTasks';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import type { ProductionTask, ProductionTaskHoldAction, ProductionTaskStatus } from '@/types/productionTask';
import { isTaskReadyForScheduling, taskWriteResultNotice } from '../productionTaskDisplay';

type TaskResult = { data: ProductionTask; etag: string };

interface ReasonPrompt {
  title: string;
  message: string;
  confirm: string;
  cancel?: string;
  /** 不填则原因可空 */
  required?: string;
  warning?: boolean;
}

const OPEN_STATUSES: ProductionTaskStatus[] = ['DRAFT', 'PENDING_VALIDATION', 'READY', 'IN_PRODUCTION', 'PAUSED'];

const isDismissed = (cause: unknown) => cause === 'cancel' || cause === 'close';

/** 任务单详情页的操作权限和状态流转 */
export function useTaskActions(task: Ref<ProductionTask | null>, etag: Ref<string>) {
  const router = useRouter();
  const auth = useAuthStore();
  const actionLoading = ref(false);

  const pmcApproval = computed(() => auth.user?.production_task_pmc_approval_enabled !== false);

  function apply(result: TaskResult) {
    task.value = result.data;
    etag.value = result.etag;
  }

  /** 后端给了本单可用的权限就以它为准，否则用账号权限 */
  function canTask(permission: string, legacy = permission) {
    const allowed = task.value?.allowed_permissions;
    return allowed === undefined ? auth.moduleCan(permission, legacy) : allowed.includes(permission);
  }

  const inStatus = (...statuses: ProductionTaskStatus[]) => Boolean(task.value && statuses.includes(task.value.status));

  const canEdit = computed(
    () =>
      (canTask('production_tasks.change_productiontask') || canTask('access_control.edit_productionplan')) &&
      inStatus(...OPEN_STATUSES)
  );
  const canSubmit = computed(() => canTask('production_tasks.submit_productiontask') && inStatus('DRAFT'));
  const canConfirm = computed(
    () => pmcApproval.value && canTask('production_tasks.confirm_productiontask') && inStatus('PENDING_VALIDATION')
  );
  const hasScheduleAccess = computed(
    () =>
      auth.hasPermission('production_scheduling.view_productionschedule') &&
      auth.hasPermission('production_scheduling.add_productionschedule')
  );
  const canSchedule = computed(
    () => hasScheduleAccess.value && isTaskReadyForScheduling(task.value, pmcApproval.value)
  );
  const awaitingScheduleBoms = computed(
    () =>
      hasScheduleAccess.value &&
      !pmcApproval.value &&
      inStatus('PENDING_VALIDATION', 'READY') &&
      task.value?.bom_status !== 'VERIFIED'
  );
  const canFinish = computed(
    () =>
      canTask('access_control.finish_productiontask', 'production_tasks.change_productiontask') &&
      inStatus('IN_PRODUCTION')
  );
  const canStart = computed(() => canTask('production_tasks.start_productiontask') && inStatus('READY'));
  const canCancel = computed(
    () =>
      canTask('access_control.cancel_productiontask', 'production_tasks.change_productiontask') &&
      inStatus(...OPEN_STATUSES)
  );
  const canPause = computed(() => canTask('access_control.pause_productiontask') && inStatus('READY', 'IN_PRODUCTION'));
  const canResume = computed(() => canTask('access_control.resume_productiontask') && inStatus('PAUSED'));

  async function submitTask() {
    if (!task.value || !canSubmit.value) return;
    const { id, task_number: number } = task.value;
    const target = pmcApproval.value ? '提交 PMC' : '提交待检验';
    try {
      await ElMessageBox.confirm(
        pmcApproval.value ? '提交后状态将变为“待 PMC 确认”。' : '提交后进入待检验，整单产品的 BOM 都确认后可计划排产。',
        target,
        { type: 'warning', confirmButtonText: '确认提交', cancelButtonText: '取消' }
      );
    } catch {
      return;
    }
    actionLoading.value = true;
    try {
      apply(await submitProductionTask(id, etag.value));
      ElMessage.success(pmcApproval.value ? '已提交 PMC 确认。' : '已提交待检验。');
    } catch (cause) {
      ElMessage.error(taskWriteResultNotice(cause, number, target) ?? apiErrorMessage(cause));
    } finally {
      actionLoading.value = false;
    }
  }

  /** 先填原因，再带着当前版本号提交 */
  async function runWithReason(
    prompt: ReasonPrompt,
    send: (id: string, reason: string) => Promise<TaskResult>,
    success: string
  ) {
    if (!task.value || actionLoading.value) return;
    const { id } = task.value;
    try {
      const { value } = await ElMessageBox.prompt(prompt.message, prompt.title, {
        type: prompt.warning ? 'warning' : undefined,
        inputType: 'textarea',
        confirmButtonText: prompt.confirm,
        cancelButtonText: prompt.cancel ?? '取消',
        inputValidator: text => {
          const reason = String(text || '').trim();
          if (prompt.required && !reason) return prompt.required;
          return prompt.required || reason.length <= 1000 ? true : '原因最多 1000 字。';
        }
      });
      actionLoading.value = true;
      apply(await send(id, value.trim()));
      ElMessage.success(success);
    } catch (cause) {
      if (!isDismissed(cause)) ElMessage.error(apiErrorMessage(cause));
    } finally {
      actionLoading.value = false;
    }
  }

  async function finishTask() {
    if (!task.value || !canFinish.value) return;
    // 来自销售订单的任务要核对数量和批次，统一在列表页的完结窗口处理
    if (task.value.sales_order_id) {
      await router.push({ name: 'production-tasks', query: { finish: task.value.id } });
      return;
    }
    await runWithReason(
      {
        title: '完成生产',
        message: '请输入完工说明。',
        confirm: '确认完成',
        required: '请填写完工说明。',
        warning: true
      },
      (id, reason) => finishProductionTask(id, reason, etag.value),
      '生产任务已完成。'
    );
  }

  async function startTask() {
    if (!canStart.value) return;
    await runWithReason(
      {
        title: '开始生产',
        message: '请先完成计划排产。订金未到账而允许先生产时，填写允许先生产原因。',
        confirm: '确认开始'
      },
      (id, reason) => transitionProductionTask(id, 'start', etag.value, { start_waiver_reason: reason }),
      '生产任务已开始。'
    );
  }

  async function cancelTask() {
    if (!canCancel.value) return;
    await runWithReason(
      {
        title: '取消生产任务',
        message: '请填写取消原因。',
        confirm: '确认取消任务',
        cancel: '暂不取消',
        required: '请填写取消原因。',
        warning: true
      },
      (id, reason) => cancelProductionTask(id, reason, etag.value),
      '生产任务已取消。'
    );
  }

  async function changeHoldState(action: ProductionTaskHoldAction) {
    if (!(action === 'pause' ? canPause.value : canResume.value)) return;
    const label = action === 'pause' ? '暂停' : '恢复';
    await runWithReason(
      {
        title: `${label}生产任务`,
        message: `请填写${label}原因。`,
        confirm: `确认${label}`,
        required: `请填写${label}原因。`
      },
      (id, reason) => holdProductionTask(id, action, reason, etag.value),
      `生产任务已${label}。`
    );
  }

  return {
    actionLoading,
    pmcApproval,
    apply,
    canEdit,
    canSubmit,
    canConfirm,
    canSchedule,
    awaitingScheduleBoms,
    canFinish,
    canStart,
    canCancel,
    canPause,
    canResume,
    submitTask,
    startTask,
    finishTask,
    cancelTask,
    changeHoldState
  };
}
