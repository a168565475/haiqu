import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import type PendingWorkReportDialog from '../work-reports/PendingWorkReportDialog.vue';

export type PendingDialog = InstanceType<typeof PendingWorkReportDialog>;
export const pendingPhases = ['选任务单', '核对数量', '提交'];
const find = (selector: string) => () => document.querySelector(selector);

/** 核实员工打卡时填的数量 */
export function pendingSteps(dialog: PendingDialog, guide: GuideContext): GuideStep[] {
  const order = dialog.selectedOrder;
  if (dialog.status !== 'PENDING') {
    return [
      {
        key: 'pending-tab',
        phase: 0,
        text: '点「待提交」。',
        target: find('.wr-pending-toolbar .el-radio-group'),
        done: false
      }
    ];
  }
  if (!order) {
    return [
      {
        key: 'pick-date',
        phase: 0,
        text: '这一天没有等着核实的报工。',
        tip: '员工打卡时填了数量才会出现在这里。要看别的日子，在这里换日期。',
        target: find('.wr-pending-toolbar .el-date-editor'),
        done: false
      }
    ];
  }
  const checked = `checked:${order.task_id}:${order.work_date}`;
  return [
    {
      key: `check:${order.task_id}`,
      phase: 1,
      text: `看一下「${order.task_number}」每个人报的数量对不对。`,
      tip: `一共 ${order.row_count} 条。左边可以换别的任务单。有不对的，点数量旁边的「改」改成对的，不算他的填 0；员工原来报的会留着。`,
      target: find('.pending-details'),
      done: guide.settled.has(checked),
      action: { label: '都对', run: () => guide.settle(checked) }
    },
    {
      key: `submit:${order.task_id}`,
      phase: 2,
      text: order.can_confirm ? '点「整单提交」，这张单就算进工资了。' : '你不能提交这张单，请让这个车间的主任来核实。',
      target: order.can_confirm ? find('.pending-panel-header .el-button--primary') : find('.pending-orders'),
      done: false
    }
  ];
}
