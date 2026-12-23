import { formatDateTime } from '@/utils/format';
import type { StatusTone } from '@/components/list/status-tone';
import type { AccessEmployee } from '@/types/access';

const employeeStatuses: Record<string, { label: string; tone: StatusTone }> = {
  ACTIVE: { label: '在职', tone: 'done' },
  INACTIVE: { label: '停用', tone: 'waiting' },
  LEFT: { label: '离职', tone: 'neutral' }
};

export const employeeStatusTag = (status: string) =>
  employeeStatuses[status] || { label: status, tone: 'neutral' as const };

export function accountStatusTag(employee: AccessEmployee): { label: string; tone: StatusTone } {
  if (!employee.username) return { label: '未开通', tone: 'neutral' };
  return employee.account_active ? { label: '启用', tone: 'done' } : { label: '停用', tone: 'waiting' };
}

/** 后端没有返回登录记录时写 UNKNOWN，不能当成没登录过 */
export function lastLoginText(employee: AccessEmployee) {
  if (!employee.username) return '—';
  if (employee.last_login === undefined) return 'UNKNOWN';
  return employee.last_login ? formatDateTime(employee.last_login) : '未登录';
}

export const loginCountText = (employee: AccessEmployee) =>
  employee.username ? (employee.login_count ?? 'UNKNOWN') : '—';
