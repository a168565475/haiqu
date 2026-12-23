import { apiErrorMessage } from '@/utils/api-error';
import type { StatusTone } from '@/components/list/status-tone';
import type { WageScheme, WageSchemeStatus } from '@/types/workshopReporting';

export const wageStatusTone: Record<WageSchemeStatus, StatusTone> = {
  DRAFT: 'neutral',
  PENDING_APPROVAL: 'waiting',
  APPROVED: 'done',
  RETURNED: 'danger',
  SUPERSEDED: 'neutral'
};

export const wageStatusOptions: Array<{ value: WageSchemeStatus; label: string }> = [
  { value: 'DRAFT', label: '草稿' },
  { value: 'PENDING_APPROVAL', label: '待厂长审批' },
  { value: 'APPROVED', label: '已批准' },
  { value: 'RETURNED', label: '已退回' },
  { value: 'SUPERSEDED', label: '已替代' }
];

/** 有上一版的是变更，否则是新增 */
export const schemeType = (scheme: WageScheme) => (scheme.parent_scheme ? '变更' : '新增');

export const craftNames = (scheme: WageScheme) => scheme.crafts.map(item => item.name).join('、');

export const wageListError = (error: unknown) => apiErrorMessage(error, { fallback: '工价方案加载失败。' });

export const wageActionError = (error: unknown) => apiErrorMessage(error, { fallback: '操作失败。' });
