import { apiErrorMessage } from '@/utils/api-error';
import type { StatusTone } from '@/components/list/status-tone';
import type { WageScheme, WageSchemeStatus } from '@/types/workshopReporting';

export const wageStatusTone: Record<WageSchemeStatus, StatusTone> = {
  DRAFT: 'neutral',
  PENDING_APPROVAL: 'waiting',
  PENDING_FINAL: 'waiting',
  APPROVED: 'done',
  RETURNED: 'danger',
  SUPERSEDED: 'neutral'
};

/** TO_APPROVE 是后端按当前这个人算的：厂长看到等厂长批的，总经理看到等总经理批的 */
export type WageStatusFilter = WageSchemeStatus | 'TO_APPROVE';

export const wageStatusOptions: Array<{ value: WageStatusFilter; label: string }> = [
  { value: 'TO_APPROVE', label: '等我审批' },
  { value: 'DRAFT', label: '草稿' },
  { value: 'PENDING_APPROVAL', label: '待厂长审批' },
  { value: 'PENDING_FINAL', label: '待总经理审批' },
  { value: 'APPROVED', label: '已批准' },
  { value: 'RETURNED', label: '已退回' },
  { value: 'SUPERSEDED', label: '已替代' }
];

export const wageStatusText = (scheme: Pick<WageScheme, 'status' | 'status_display'>) =>
  scheme.status === 'PENDING_APPROVAL' ? '待厂长审批' : scheme.status_display;

/** 有上一版的是变更，否则是新增 */
export const schemeType = (scheme: WageScheme) => (scheme.parent_scheme ? '变更' : '新增');

export const craftNames = (scheme: WageScheme) => scheme.crafts.map(item => item.name).join('、');

export const wageListError = (error: unknown) => apiErrorMessage(error, { fallback: '工价方案加载失败。' });

export const wageActionError = (error: unknown) => apiErrorMessage(error, { fallback: '操作失败。' });
