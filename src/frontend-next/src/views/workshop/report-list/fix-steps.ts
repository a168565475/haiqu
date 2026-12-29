import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import type { WorkReport } from '@/types/workshopReporting';

export interface FixState {
  mode: 'edit' | 'delete';
  /** 右边正显示的那一次报工 */
  report: WorkReport | null;
  canEdit: boolean;
  /** 删除窗口开着 */
  deleting: boolean;
  reason: string;
}

export const fixPhases = { edit: ['找到那次报工', '去修改'], delete: ['找到那次报工', '写原因', '确认删除'] };
const find = (selector: string) => () => document.querySelector(selector);

function deleteSteps(reason: string, release: () => void): GuideStep[] {
  return [
    {
      key: 'reason',
      phase: 1,
      text: '写一下为什么删，比如「报重了」。',
      tip: '删了就找不回来，数量和工钱会重新算。只是数字填错的，不用删，改一下就行。',
      target: find('#work-report-delete-reason'),
      done: Boolean(reason.trim()),
      hold: 'choosing',
      action: reason.trim() ? { label: '写好了', run: release } : undefined
    },
    {
      key: 'confirm',
      phase: 2,
      text: '确定要删，就点「确认删除」。',
      target: find('.work-report-delete-actions .delete-confirm'),
      done: false
    }
  ];
}

/** 改、删报工：先在左边找到那一次，再点右边的按钮 */
export function fixSteps({ mode, report, canEdit, deleting, reason }: FixState, guide: GuideContext): GuideStep[] {
  if (deleting) return deleteSteps(reason, guide.release);
  if (!report) {
    return [
      {
        key: 'no-report',
        phase: 0,
        text: '这里没有报工记录。',
        tip: '在上面换个车间，或者打任务单号找。',
        target: find('.list-filters'),
        done: false
      }
    ];
  }
  const { task_number: number } = report.production_task;
  const picked = `picked:${report.id}`;
  const verb = mode === 'edit' ? '改' : '删';
  const allowed = mode === 'edit' ? canEdit : report.can_delete;
  return [
    {
      key: `pick:${report.id}`,
      phase: 0,
      text: `在左边点要${verb}的那一次报工，右边会显示明细。`,
      tip: `现在选的是「${number}」${report.production_date} 报的，共 ${report.line_count} 条。没看到的，在上面打任务单号找。`,
      target: find('[data-testid="work-report-list"]'),
      done: guide.settled.has(picked),
      action: { label: `就${verb}这一次`, run: () => guide.settle(picked) }
    },
    {
      key: `${mode}:${report.id}`,
      phase: 1,
      text: allowed ? `点「${mode === 'edit' ? '编辑' : '删除'}」。` : `这一次你${verb}不了。`,
      tip: allowed ? undefined : '不是你车间的报工，请找这个车间的主任或厂长。',
      target: find(`[data-testid="${mode}-work-report"]`),
      done: false
    }
  ];
}
