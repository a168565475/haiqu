import type { LocationQuery } from 'vue-router';
import { isTaskIssueScope, taskIssueLabels } from '@/types/materialIssue';
import type { TaskIssueScope } from '@/types/materialIssue';

/** 每种作业计划固定对应一个领料车间 */
export const planWorkshopNames: Record<string, string> = {
  METAL: '金工车间',
  CUTTING: '车缝车间',
  SEWING: '车缝车间',
  ASSEMBLY: '装配车间'
};

export const planCategoryLabels: Record<string, string> = {
  METAL: '金工计划',
  CUTTING: '裁剪计划',
  SEWING: '车缝计划',
  ASSEMBLY: '装配计划'
};

/** 旧的包材新建链接进入装配领料。历史草稿仍从原单读取领料方式 */
export const isLegacyPackagingLink = (query: LocationQuery, editing: boolean) =>
  !editing && query.issue_scope === 'TASK_PACKAGING';

export function scopeFromQuery(query: LocationQuery, editing: boolean): TaskIssueScope | undefined {
  if (isLegacyPackagingLink(query, editing)) return 'TASK_ASSEMBLY';
  if (query.issue_scope !== null && query.issue_scope !== undefined) {
    return isTaskIssueScope(query.issue_scope) ? query.issue_scope : undefined;
  }
  return query.assembly_tubes === '1' && query.plan_category === 'ASSEMBLY' ? 'TASK_ASSEMBLY' : undefined;
}

export function issueFormTitle(scope: TaskIssueScope | undefined, editing: boolean): string {
  if (scope === 'TASK_PACKAGING') return '整单包材领料';
  if (scope === 'TASK_METAL') return '整单管材领料';
  if (scope) return taskIssueLabels[scope];
  return editing ? '修改车间领料单' : '新增车间领料单';
}

/** 当前时间，精确到分钟并带本机时区，格式与日期控件的 value-format 一致 */
export function currentMinuteValue(): string {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, '0');
  const offset = -now.getTimezoneOffset();
  const zone = `${offset >= 0 ? '+' : '-'}${pad(Math.floor(Math.abs(offset) / 60))}:${pad(Math.abs(offset) % 60)}`;
  const day = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  return `${day}T${pad(now.getHours())}:${pad(now.getMinutes())}:00${zone}`;
}
