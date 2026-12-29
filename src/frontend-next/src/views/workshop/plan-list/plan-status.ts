import { formatWageMoney, sumWageAmounts } from '@/utils/wageMoney';
import type { StatusTone } from '@/components/list/status-tone';
import type { ScheduleItem } from '@/types/productionScheduling';
import type { PlanWageStatus } from '@/types/workshopReporting';
import { compactValues } from '../workshopPlanTasks';
import type { WorkshopPlanTask } from '../workshopPlanTasks';

export const wageStatusLabels: Record<string, string> = {
  APPROVED: '工价已批准',
  PENDING_APPROVAL: '工价待厂长批',
  PENDING_FINAL: '工价待总经理批',
  DRAFT: '工价草稿',
  RETURNED: '工价已退回',
  NO_EFFECTIVE_VERSION: '日期无工价',
  CONFLICT: '工价冲突',
  FORBIDDEN: '无车间权限',
  UNAVAILABLE: '范围异常',
  NOT_CREATED: '未建工价',
  SUPERSEDED: '旧工价'
};

const wageStatusTones: Record<string, StatusTone> = {
  APPROVED: 'done',
  PENDING_APPROVAL: 'waiting',
  PENDING_FINAL: 'waiting',
  RETURNED: 'danger',
  NO_EFFECTIVE_VERSION: 'waiting',
  CONFLICT: 'danger',
  UNAVAILABLE: 'danger'
};

const jobStatusTones: Record<string, StatusTone> = {
  IN_PROGRESS: 'active',
  COMPLETED: 'done',
  PAUSED: 'waiting',
  CANCELLED: 'danger'
};

export interface PlanWageSource {
  statuses: Record<string, PlanWageStatus>;
  /** 工价状态接口出错时，没有状态的行显示为加载失败，不能当成“未建工价” */
  failed: boolean;
}

function wageStatusLabel(row: ScheduleItem, { statuses, failed }: PlanWageSource) {
  const status = statuses[row.id]?.status;
  if (!status && failed) return '状态加载失败';
  return wageStatusLabels[status || 'NOT_CREATED'];
}

function wageStatusTone(row: ScheduleItem, { statuses, failed }: PlanWageSource): StatusTone {
  const status = statuses[row.id]?.status;
  if (!status && failed) return 'danger';
  return wageStatusTones[status || 'NOT_CREATED'] ?? 'neutral';
}

function progressLabel(row: ScheduleItem, { statuses, failed }: PlanWageSource) {
  const status = statuses[row.id];
  if (!status) return failed ? '加载失败' : '—';
  return status.progress_percent === null || status.progress_percent === undefined
    ? '待设置工价'
    : `${status.progress_percent}%`;
}

/** 各款颜色一致才用该颜色，不一致用灰色，避免以偏概全 */
function sharedTone(tones: StatusTone[]): StatusTone {
  return new Set(tones).size === 1 ? tones[0]! : 'neutral';
}

export function taskJobStatus({ members }: WorkshopPlanTask, { statuses }: PlanWageSource) {
  return {
    label: compactValues(members.map(row => statuses[row.id]?.plan_status_display || row.job_status_display))!,
    tone: sharedTone(members.map(row => jobStatusTones[statuses[row.id]?.plan_status || row.job_status] ?? 'neutral'))
  };
}

export function taskWageStatus({ members }: WorkshopPlanTask, source: PlanWageSource) {
  return {
    label: compactValues(members.map(row => wageStatusLabel(row, source)))!,
    tone: sharedTone(members.map(row => wageStatusTone(row, source)))
  };
}

export function taskProgress({ members }: WorkshopPlanTask, source: PlanWageSource) {
  const labels = [...new Set(members.map(row => progressLabel(row, source)))];
  return labels.length === 1 ? labels[0]! : '分款查看';
}

export function taskWage({ members }: WorkshopPlanTask, { statuses }: PlanWageSource) {
  const amounts = members.map(row => statuses[row.id]?.estimated_wage ?? null);
  if (amounts.every(value => value === null)) return '—';
  if (amounts.includes(null)) return '分款查看';
  return formatWageMoney(sumWageAmounts(amounts));
}
