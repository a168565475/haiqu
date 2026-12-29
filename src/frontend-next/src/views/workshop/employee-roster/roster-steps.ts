import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import type { EmployeeRoster } from './use-employee-roster';

const byTestId = (id: string) => () => document.querySelector(`[data-testid="${id}"]`);
const field = (id: string) => () => byTestId(id)()?.closest('.el-input, .el-select, .el-textarea');

export const rosterPhases = ['加人', '设岗位'];

function addSteps({ addForm, addNames, editableWorkshops }: EmployeeRoster, guide: GuideContext): GuideStep[] {
  const count = addNames.value.length;
  return [
    {
      key: 'add-workshop',
      phase: 0,
      text: '加到哪个车间？',
      target: field('roster-add-workshop'),
      done: editableWorkshops.value.length < 2 || Boolean(addForm.workshop)
    },
    {
      key: 'add-names',
      phase: 0,
      text: '写上姓名，一行写一个人。',
      tip: count ? `已写 ${count} 人。` : '可以一次写好几个人，写完一个按回车换行。',
      target: field('roster-names'),
      done: count > 0 && guide.settled.has('add-names'),
      action: count ? { label: '写好了', run: () => guide.settle('add-names') } : undefined
    },
    {
      key: 'add-save',
      phase: 0,
      text: `点「${count > 1 ? `添加 ${count} 人` : '确认添加'}」。`,
      tip: addForm.error,
      target: byTestId('roster-add-save'),
      done: false
    }
  ];
}

const editSteps = ({ editForm }: EmployeeRoster): GuideStep[] => [
  {
    key: 'edit-workshop',
    phase: 1,
    text: '先选车间。',
    target: field('roster-edit-workshop'),
    done: Boolean(editForm.workshop)
  },
  {
    key: 'edit-position',
    phase: 1,
    text: `「${editForm.employee?.name ?? ''}」是什么岗位？`,
    tip: '比如「装配」「焊工」。填完按回车。',
    target: field('roster-position'),
    done: Boolean(editForm.position.trim()),
    hold: 'typing',
    autoFocus: true
  },
  {
    key: 'edit-save',
    phase: 1,
    text: '是车间主管的勾上「是主管」，然后点「保存」。',
    tip: editForm.error,
    target: byTestId('roster-edit-save'),
    done: false
  }
];

/** 加人和设岗位两件事都做完，或者说过不用做 */
export function rosterFinished(
  { rows, addedCount, addForm, editForm, loading, busy }: EmployeeRoster,
  settled: Set<string>
) {
  if (addForm.visible || editForm.visible || loading.value || busy.value) return false;
  if (settled.has('skip-position')) return true;
  const added = addedCount.value > 0 || settled.has('skip-add');
  return added && !rows.value.some(row => row.can_edit && !row.position);
}

export function rosterSteps(roster: EmployeeRoster, guide: GuideContext): GuideStep[] {
  if (roster.addForm.visible) return addSteps(roster, guide);
  if (roster.editForm.visible) return editSteps(roster);
  const waiting = roster.rows.value.filter(row => row.can_edit && !row.position);
  return [
    {
      key: 'open-add',
      phase: 0,
      text: '点「添加员工」。',
      tip: '用企业微信的人会自动出现，这里只加不用企业微信的人。',
      target: byTestId('roster-add'),
      done: roster.addedCount.value > 0 || guide.settled.has('skip-add'),
      action: { label: '不用加人，去设岗位', run: () => guide.settle('skip-add') }
    },
    {
      key: `open-edit:${waiting[0]?.id ?? ''}`,
      phase: 1,
      text: waiting.length ? `还有 ${waiting.length} 人没设岗位，点「${waiting[0]!.name}」。` : '岗位都设好了。',
      tip: '以后要改岗位、设主管、移除，也是点卡片。',
      target: () => document.querySelector('[data-testid="roster-card"][data-unset]'),
      done: false,
      action: { label: waiting.length ? '先不设' : '知道了', run: () => guide.settle('skip-position') }
    }
  ];
}
