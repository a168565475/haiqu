import type { ProductionTaskStatus } from '@/types/productionTask';

export interface ProgressStep {
  status: ProductionTaskStatus;
  label: string;
}

const standardSteps: ProgressStep[] = [
  { status: 'DRAFT', label: '草稿' },
  { status: 'PENDING_VALIDATION', label: '待 PMC 确认' },
  { status: 'READY', label: '已接单' },
  { status: 'IN_PRODUCTION', label: '生产中' },
  { status: 'COMPLETED', label: '已完成' }
];
const pausedStep: ProgressStep = { status: 'PAUSED', label: '已暂停' };

/** 不启用 PMC 确认时，草稿和已接单只在任务正处于该状态时出现 */
function stepsWithoutPmc(current: ProductionTaskStatus) {
  return standardSteps
    .filter(step => !['DRAFT', 'READY'].includes(step.status) || step.status === current)
    .map(step => {
      if (step.status === 'PENDING_VALIDATION') return { ...step, label: '待检验' };
      return step.status === 'COMPLETED' && current === 'PAUSED' ? pausedStep : step;
    });
}

export function progressSteps(current: ProductionTaskStatus, pmcApproval: boolean): ProgressStep[] {
  if (current === 'CANCELLED') return [{ status: 'CANCELLED', label: '已取消' }];
  if (!pmcApproval) return stepsWithoutPmc(current);
  return current === 'PAUSED' ? [...standardSteps.slice(0, 4), pausedStep] : standardSteps;
}
