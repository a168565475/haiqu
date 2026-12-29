import type { GuideStep } from '@/hooks/use-step-guide';
import type { MaterialIssue } from '@/types/materialIssue';

export interface FixState {
  issue: Pick<MaterialIssue, 'status' | 'created_by'>;
  canEdit: boolean;
  /** 仓库退回时写的原因 */
  reason?: string;
}

export const fixPhases = ['看能不能改', '改好再提交'];

/** 领料单只有草稿和退回的能改，别的状态说清楚该找谁 */
export function fixSteps({ issue, canEdit, reason }: FixState, close: () => void): GuideStep[] {
  const stop = (text: string, tip: string): GuideStep[] => [
    { key: 'stop', phase: 0, text, tip, done: false, action: { label: '知道了', run: close } }
  ];
  if (issue.status === 'ISSUED') {
    return stop('仓库已经发料，这张单改不了。', '领多了，把料送回仓库，请仓库登记退料。领少了，再开一张领料单。');
  }
  if (issue.status === 'PENDING_REVIEW') {
    return stop(
      '这张单在仓库手里，车间现在改不了。',
      '请仓库打开这张单，点「退回修改」。退回以后，再点一次「教我改领料单」。'
    );
  }
  if (!canEdit) return stop('这张单只能由开单的人改。', `是${issue.created_by.name}开的，请本人来改。`);
  return [
    {
      key: 'edit',
      phase: 0,
      text: reason ? `仓库退回的原因：${reason}` : '这张单还没交给仓库，可以改。',
      tip: '点「修改领料单」。',
      target: () => document.querySelector('[data-testid="edit-issue"]'),
      done: false
    }
  ];
}
