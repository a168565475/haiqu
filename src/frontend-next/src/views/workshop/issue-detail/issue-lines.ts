import { isRawIssuePipe, issuePipeLengthText, issueQuantityText } from '@/utils/materialIssueQuantities';
import { isTaskIssueScope } from '@/types/materialIssue';
import type { MaterialIssue, MaterialIssueLine } from '@/types/materialIssue';
import {
  attributeFields,
  isDirectLine,
  issueColor,
  materialValue,
  specificationValue
} from '../material-issues/materialIssueDisplay';

const sectionLabels: Record<string, string> = {
  PROFILE: '管材类',
  HARDWARE: '五金件',
  PLASTIC: '塑料件类',
  AUXILIARY: '辅料类',
  FABRIC: '面料类',
  PACKAGING: '包材类',
  SEMI: '裁片与部位半成品'
};
export const sectionText = (value?: string | null) => (value ? sectionLabels[value] || value : '—');

export const numberText = (value: string | null | undefined) =>
  value === null || value === undefined ? '—' : issueQuantityText(value);

export const isTaskIssue = (issue: MaterialIssue) => Boolean(issue.issue_scope && issue.issue_scope !== 'PRODUCT');
export const isSewingIssue = (issue: MaterialIssue) =>
  issue.issue_scope === 'TASK_SEWING' || issue.plan_category === 'SEWING';
/** 金工车间按整根领管材，其余车间按支申请、按根扣库 */
export const usesRoots = (issue: MaterialIssue) => issue.workshop?.name === '金工车间';

export const isPublicLine = (issue: MaterialIssue, line: MaterialIssueLine) =>
  line.stock_mode === 'PUBLIC_V2' || issue.stock_mode === 'PUBLIC_V2';

/** 整单领料和半成品显示实物颜色，其余优先显示 BOM 颜色 */
export const lineColor = (issue: MaterialIssue, line: MaterialIssueLine) =>
  issueColor(line, line.line_type === 'SEMI' || isTaskIssueScope(issue.issue_scope));

export function overStock(line: MaterialIssueLine): boolean {
  const available = isDirectLine(line)
    ? (line.direct_available_quantity ?? line.max_issue_quantity)
    : line.max_issue_quantity;
  return available !== null && available !== undefined && Number(line.requested_quantity) > Number(available);
}

export const wasReturned = (line: MaterialIssueLine) => Number(line.returned_quantity) > 0;

/** 出库后各库区的实际扣减，一条领料明细可能扣多个库区 */
export function stockDeductions(issue: MaterialIssue) {
  return issue.lines.flatMap(line => {
    const byRoot = usesRoots(issue) && isRawIssuePipe(line);
    return (line.public_stock_allocations || []).map(allocation => ({
      ...allocation,
      requested_quantity: byRoot ? allocation.stock_quantity : allocation.requested_quantity,
      meter_quantity: byRoot ? null : (allocation.meter_quantity ?? null),
      request_unit: byRoot ? allocation.stock_unit : line.unit,
      line_type: line.line_type,
      material_name: line.conversion_snapshot?.part_name || line.material_name,
      bom_attributes: attributeFields(line),
      material: materialValue(line),
      specification: specificationValue(line),
      color: lineColor(issue, line),
      pipe_length_text: issuePipeLengthText(line, 'raw_bar_length_m'),
      cutting_length_text: issuePipeLengthText(line, 'cutting_length_mm')
    }));
  });
}
