import type { StatusTone } from '@/components/list/status-tone';
import type { PlanCategory } from '@/types/productionScheduling';
import type { ScheduleInternalPlan } from '@/types/scheduleExecution';

export const planCategories: Record<PlanCategory, { label: string; path: string }> = {
  METAL: { label: '金工计划', path: '/workshop/plans/metalworking' },
  CUTTING: { label: '裁剪计划', path: '/workshop/plans/cutting' },
  SEWING: { label: '车缝计划', path: '/workshop/plans/sewing' },
  ASSEMBLY: { label: '装配计划', path: '/workshop/plans/assembly' }
};

const wageLabels: Record<string, string> = {
  APPROVED: '工价已批准',
  PENDING_APPROVAL: '工价待审批',
  DRAFT: '工价草稿',
  RETURNED: '工价已退回',
  NO_EFFECTIVE_VERSION: '日期无工价',
  CONFLICT: '工价冲突',
  FORBIDDEN: '无车间权限',
  UNAVAILABLE: '范围异常',
  NOT_CREATED: '未建工价',
  SUPERSEDED: '旧工价'
};

const toneStatuses: Array<[StatusTone, string[]]> = [
  ['done', ['APPROVED', 'COMPLETED', 'ISSUED', 'ENDED']],
  ['active', ['PROCESSING', 'IN_PROGRESS', 'PENDING_REVIEW']],
  ['danger', ['RETURNED', 'CONFLICT', 'UNAVAILABLE', 'CANCELLED']],
  ['waiting', ['PENDING_APPROVAL', 'PENDING_FINAL', 'NO_EFFECTIVE_VERSION', 'PENDING_DISPATCH']]
];

const waitingForWage = [
  'NOT_CREATED',
  'DRAFT',
  'PENDING_APPROVAL',
  'PENDING_FINAL',
  'RETURNED',
  'NO_EFFECTIVE_VERSION'
];

export function statusTone(status: string): StatusTone {
  return toneStatuses.find(([, statuses]) => statuses.includes(status))?.[0] ?? 'neutral';
}

export const wageLabel = (status: string) => wageLabels[status] || '暂不可用';

export function progressText(row: ScheduleInternalPlan): string {
  if (row.progress_percent !== null) return `${row.progress_percent}%`;
  if (!row.can_view_reports) return '无查看权限';
  return waitingForWage.includes(row.wage_status) ? '待设置工价' : '暂不可用';
}
