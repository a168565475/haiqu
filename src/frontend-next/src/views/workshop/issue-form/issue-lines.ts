import { isRawIssuePipe, issuePipeRootCount, issueRequestedQuantity } from '@/utils/materialIssueQuantities';
import { decimalUnits } from '@/utils/outsourcingQuantities';
import type { MaterialIssueLine, MaterialRequirement } from '@/types/materialIssue';

type Quantities = Record<string, string>;

export function omittedQuantity(value: string | undefined): boolean {
  const text = String(value ?? '').trim();
  return text === '' || decimalUnits(text) === 0n;
}

/** 数量按万分之一为单位计算，避免小数误差 */
function decimalText(amount: bigint): string {
  return `${amount / 10000n}.${String(amount % 10000n).padStart(4, '0')}`.replace(/\.?0+$/, '') || '0';
}

function toScaled(value: string): bigint {
  const [whole, fraction = ''] = String(value || '0').split('.');
  return BigInt(whole || '0') * 10000n + BigInt(fraction.padEnd(4, '0').slice(0, 4) || '0');
}

/** 旧库存半成品要拆到具体余额行，按顺序扣满一行再扣下一行 */
function splitBalances(item: MaterialRequirement, quantity: string | undefined) {
  let remaining = decimalUnits(quantity) || 0n;
  return (item.semi_balance_allocations ?? []).flatMap(allocation => {
    if (remaining <= 0n) return [];
    const capacity = decimalUnits(allocation.max_issue_quantity) || 0n;
    const amount = remaining < capacity ? remaining : capacity;
    remaining -= amount;
    return amount > 0n ? [{ requirement_id: allocation.balance_id, requested_quantity: decimalText(amount) }] : [];
  });
}

/** 提交给接口的领料明细 */
export function requestLines(rows: MaterialRequirement[], selected: Quantities, pipeInRoots: boolean) {
  return rows.flatMap(item => {
    if (item.stock_mode !== 'PUBLIC_V2' && item.line_type === 'SEMI' && item.semi_balance_allocations?.length) {
      return splitBalances(item, selected[item.requirement_id]);
    }
    return [
      {
        requirement_id: item.requirement_id,
        requested_quantity: issueRequestedQuantity(selected[item.requirement_id] || '', item, pipeInRoots),
        ...(item.source_kind === 'CUTTING_DIRECT' ? { source_kind: 'CUTTING_DIRECT' } : {})
      }
    ];
  });
}

/** 旧单按库存余额保存，要找回现在合并后的那一行 */
function legacyMatch(line: MaterialIssueLine, requirements: MaterialRequirement[]) {
  return requirements.find(
    item =>
      item.stock_mode !== 'PUBLIC_V2' &&
      item.semi_balance_allocations?.some(allocation => allocation.balance_id === line.requirement_id)
  );
}

/** 原单里已不在当前可领范围的明细 */
export function missingLines(lines: MaterialIssueLine[], requirements: MaterialRequirement[]) {
  const available = new Set(requirements.map(item => item.requirement_id));
  return lines.filter(line => !available.has(line.requirement_id) && !legacyMatch(line, requirements));
}

/** 从原单还原各行申请数量和领料来源；管材不能换算成整根时返回该行 */
export function restoreQuantities(
  lines: MaterialIssueLine[],
  requirements: MaterialRequirement[],
  pipeInRoots: boolean
): { quantities: Map<string, string>; invalid?: MaterialIssueLine } {
  const quantities = new Map<string, string>();
  for (const line of lines) {
    const key = legacyMatch(line, requirements)?.requirement_id || line.requirement_id;
    const requirement = requirements.find(item => item.requirement_id === key);
    if (requirement) requirement.source_kind = line.source_kind || line.conversion_snapshot?.source_kind || 'STOCK';
    const requested =
      pipeInRoots && isRawIssuePipe(line) ? issuePipeRootCount(line.requested_quantity, line) : line.requested_quantity;
    if (requested === null) return { quantities, invalid: line };
    quantities.set(key, decimalText(toScaled(quantities.get(key) || '0') + toScaled(requested || '0')));
  }
  return { quantities };
}
