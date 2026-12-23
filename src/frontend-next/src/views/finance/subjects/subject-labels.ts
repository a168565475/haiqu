import type { StatusTone } from '@/components/list/status-tone';
import type { FinanceSubject } from '@/types/financeSubjects';

export const levelLabels = ['费用类型', '一级科目', '二级科目'];

export type SubjectAction = 'detail' | 'edit' | 'toggle' | 'delete' | 'expand';

export function effectiveTag(row: FinanceSubject): { label: string; tone: StatusTone } {
  if (row.effective_status === 'ACTIVE') return { label: '启用', tone: 'done' };
  return { label: row.blocked_by_ancestor || '自身停用', tone: 'neutral' };
}

export const optionLabel = (node: FinanceSubject) =>
  node.effective_status === 'INACTIVE' ? `${node.name}（停用）` : node.name;
