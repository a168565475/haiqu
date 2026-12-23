import { computed } from 'vue';
import type { RowAction } from '@/components/list/row-action';
import { useAuthStore } from '@/stores/auth';
import type { ProductionTaskListItem } from '@/types/productionTask';
import { isTaskReadyForScheduling } from '../productionTaskDisplay';

export type LifecycleAction = 'cancel' | 'finish';
export type TaskAction = 'view' | 'cost' | 'edit' | 'confirm' | 'schedule' | 'delete' | LifecycleAction;
type TaskAccessFields = Pick<ProductionTaskListItem, 'status' | 'allowed_permissions'>;

const closedStatuses = ['CANCELLED', 'COMPLETED'];

/** 生产任务单的操作权限，与旧页规则一致：优先用接口返回的单据权限，没有时用账号权限 */
export function useTaskAccess() {
  const auth = useAuthStore();
  const pmcApproval = computed(() => auth.user?.production_task_pmc_approval_enabled !== false);
  const canCreate = computed(() => auth.hasPermission('production_tasks.add_productiontask'));
  const canViewCost = computed(() => auth.hasPermission('production_tasks.view_productiontaskcost'));
  const canSchedule = computed(
    () =>
      auth.hasPermission('production_scheduling.view_productionschedule') &&
      auth.hasPermission('production_scheduling.add_productionschedule')
  );

  function canTask(task: TaskAccessFields, permission: string, legacy = permission) {
    return task.allowed_permissions?.includes(permission) ?? auth.moduleCan(permission, legacy);
  }

  function canEdit(task: TaskAccessFields) {
    if (closedStatuses.includes(task.status)) return false;
    return (
      canTask(task, 'production_tasks.change_productiontask') || canTask(task, 'access_control.edit_productionplan')
    );
  }

  function canChangeLifecycle(task: TaskAccessFields, action: LifecycleAction) {
    const statusAllowed = action === 'finish' ? task.status === 'IN_PRODUCTION' : !closedStatuses.includes(task.status);
    return (
      statusAllowed &&
      canTask(task, `access_control.${action}_productiontask`, 'production_tasks.change_productiontask')
    );
  }

  function canConfirm(task: TaskAccessFields) {
    return (
      pmcApproval.value &&
      task.status === 'PENDING_VALIDATION' &&
      canTask(task, 'production_tasks.confirm_productiontask')
    );
  }

  function canDelete(task: TaskAccessFields) {
    return canTask(task, 'production_tasks.delete_productiontask');
  }

  function rowActions(row: ProductionTaskListItem, deleting: boolean): Array<RowAction<TaskAction>> {
    const candidates: Array<RowAction<TaskAction> & { visible: boolean }> = [
      { key: 'view', label: '查看', visible: true },
      { key: 'cost', label: '成本', visible: canViewCost.value },
      { key: 'edit', label: '编辑', visible: canEdit(row) },
      { key: 'confirm', label: 'PMC 确认', visible: canConfirm(row) },
      {
        key: 'schedule',
        label: '计划排产',
        visible: canSchedule.value && isTaskReadyForScheduling(row, pmcApproval.value)
      },
      { key: 'finish', label: '完结生产', visible: canChangeLifecycle(row, 'finish') },
      { key: 'cancel', label: '取消订单', danger: true, divided: true, visible: canChangeLifecycle(row, 'cancel') },
      { key: 'delete', label: '删除', danger: true, disabled: deleting, visible: canDelete(row) }
    ];
    return candidates.filter(({ visible }) => visible).map(({ visible: _visible, ...action }) => action);
  }

  return { pmcApproval, canCreate, canViewCost, canChangeLifecycle, canDelete, rowActions };
}
