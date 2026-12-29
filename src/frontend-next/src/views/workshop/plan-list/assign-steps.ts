import type { GuideStep } from '@/hooks/use-step-guide';
import type EmployeeAssignmentsDialog from '@/components/workshop/EmployeeAssignmentsDialog.vue';
import type { GuideContext } from '@/components/guide/guide-context';

export type AssignDialog = InstanceType<typeof EmployeeAssignmentsDialog>;
export const assignPhases = ['选人', '选工序', '保存'];

const inDialog = (selector: string) => () =>
  [...document.querySelectorAll('.app-window-dialog')]
    .find(
      item =>
        item.getAttribute('aria-label') === '员工派工' || item.querySelector('.assignment-board, .assignment-editor')
    )
    ?.querySelector(selector);
const select = (label: string) => () => inDialog(`[aria-label="${label}"]`)()?.closest('.el-select');

/** 派工窗口：每一步都从窗口现在的内容推出 */
export function assignSteps(dialog: AssignDialog, guide: GuideContext): GuideStep[] {
  const people = dialog.employees.filter(person => person.can_manage);
  if (!people.length) {
    return [
      {
        key: 'no-people',
        phase: 0,
        text: '名单里还没有能派工的人。',
        tip: '先到「生产配置」的「车间员工」里加人、设岗位。',
        done: false
      }
    ];
  }
  if (!dialog.editing.length) {
    return [
      {
        key: 'pick-people',
        phase: 0,
        text: '给谁派活？点那个人后面的「派工」。',
        tip: '好几个人做一样的活，就先勾上他们，再点上面的「给所选员工派工」。',
        target: inDialog('.assignment-table-wrap'),
        done: false
      }
    ];
  }
  const names = dialog.editing.map(person => person.name).join('、');
  const added = dialog.changes.reduce((sum, change) => sum + change.add.length, 0);
  return [
    {
      key: 'pick-task',
      phase: 1,
      text: `「${names}」做哪张生产任务单？`,
      tip: '可以打单号找。',
      target: select('选择生产任务单或产品'),
      done: Boolean(dialog.product) || dialog.changes.length > 0
    },
    {
      key: 'no-operation',
      phase: 1,
      text: '这张单没有能派的工序，换一张。',
      tip: '工价批准以后才能派工。',
      target: select('选择生产任务单或产品'),
      done: dialog.pickable.length > 0 || dialog.changes.length > 0
    },
    {
      key: 'pick-operation',
      phase: 1,
      text: '做哪道工序？选一下，会加到下面的表里。',
      tip: added ? `已加 ${added} 道，还可以接着选。` : '可以一道一道选好几次。',
      target: select('选择工序'),
      done: dialog.changes.length > 0 && guide.settled.has('operations'),
      action: dialog.changes.length ? { label: '选好了', run: () => guide.settle('operations') } : undefined
    },
    {
      key: 'pick-line',
      phase: 1,
      text: '选装配线，每一行都要选。',
      target: inDialog('.assignment-table-wrap'),
      done: !dialog.needsLine
    },
    {
      key: 'save',
      phase: 2,
      text: '核对下面的表，对了就点「保存派工」。',
      tip: '派了工，员工打卡时才能填自己做了多少。',
      target: inDialog('.app-window-dialog__footer .el-button--primary, footer .el-button--primary'),
      done: false
    }
  ];
}
