import type { StatusTone } from '@/components/list/status-tone';
import { isTaskIssueScope, taskIssueLabels } from '@/types/materialIssue';
import type { MaterialIssue, MaterialIssueStatus } from '@/types/materialIssue';

export const issueStatusOptions: Array<{ value: MaterialIssueStatus; label: string }> = [
  { value: 'DRAFT', label: '草稿' },
  { value: 'PENDING_REVIEW', label: '待仓库审核' },
  { value: 'RETURNED', label: '已退回' },
  { value: 'ISSUED', label: '已出库' }
];

const issueStatusTone: Record<MaterialIssueStatus, StatusTone> = {
  DRAFT: 'neutral',
  PENDING_REVIEW: 'waiting',
  RETURNED: 'danger',
  ISSUED: 'done'
};

export type IssueOrdering = '-created_at' | 'created_at' | '-issue_at';

export const issueOrderingOptions: Array<{ value: IssueOrdering; label: string }> = [
  { value: '-created_at', label: '最新创建' },
  { value: 'created_at', label: '最早创建' },
  { value: '-issue_at', label: '最近领料时间' }
];

export const statusTag = (issue: Pick<MaterialIssue, 'status' | 'status_display'>) => ({
  tone: issueStatusTone[issue.status],
  label: issue.status_display
});

type ProductField = keyof NonNullable<MaterialIssue['product_summary']>[number];

const firstText = (...values: Array<string | undefined>) => values.find(Boolean) || '—';

/** 一张整单可能含多款多色，逐列去重后并列显示 */
export function toListRow(row: MaterialIssue) {
  const products = row.product_summary ?? [];
  const values = (field: ProductField) =>
    [...new Set(products.map(item => item[field].trim()).filter(value => value && value !== '—'))].join('、');
  const taskLabel = isTaskIssueScope(row.issue_scope) ? taskIssueLabels[row.issue_scope] : '';
  const product = row.assembly_products ? null : row.product;
  const batchLabels = row.assembly_products?.map(item => item.label).join('、');
  const name = firstText(values('product_name'), batchLabels, product?.product_name, taskLabel);
  return {
    ...row,
    productName: name,
    issueLabel: name === taskLabel ? '' : taskLabel,
    specification: firstText(values('specification'), product?.specification_display ?? product?.specification),
    color: firstText(values('color'), product?.color),
    material: firstText(values('material'), product?.material)
  };
}

export type IssueListRow = ReturnType<typeof toListRow>;
