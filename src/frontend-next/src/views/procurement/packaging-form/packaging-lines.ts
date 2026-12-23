import { compactDecimal } from '@/utils/compactDecimal';
import { materialAttributeTable } from '@/utils/materialAttributes';
import type { PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import type { PackagingLine, groupPackagingRows } from '../packagingPurchaseRows';
import { decimalParts, formatScaled, scaledProduct } from '../purchaseAmounts';

/** 表格里的一行：相同实物合并显示，members 是背后的各任务明细 */
export type PackagingRow = ReturnType<typeof groupPackagingRows>[number];
export type CommercialField = 'unit_price' | 'delivery_date' | 'supplier_id';

export const positive = (value: string) => (decimalParts(value)?.digits ?? 0n) > 0n;

/** 还能继续采购的包材，换过规格的排在原规格的位置 */
export function availableLines(group: PurchaseGroup): PurchaseGroupProgressLine[] {
  const external = new Set(group.progress.external_supply_line_ids ?? []);
  const { lines } = group.progress;
  const lineIds = new Set(lines.map(line => line.id));
  const replacements = new Map<string, PurchaseGroupProgressLine[]>();
  const originalLines: PurchaseGroupProgressLine[] = [];
  for (const line of lines) {
    const parent = line.source_snapshot.packaging_replaces_line_id;
    if (parent && lineIds.has(parent)) replacements.set(parent, [...(replacements.get(parent) ?? []), line]);
    else originalLines.push(line);
  }
  // 原规格余量为零时仍从原位置展开，后续再次换规格也沿用这个位置
  const withReplacements = (line: PurchaseGroupProgressLine): PurchaseGroupProgressLine[] => [
    line,
    ...(replacements.get(line.id) ?? []).flatMap(withReplacements)
  ];
  return originalLines
    .flatMap(withReplacements)
    .filter(line => !external.has(line.id) && compactDecimal(line.remaining_purchase_quantity, '') !== '0');
}

/** 各任务填得一样时返回这个值，不一样时返回 undefined */
export function commonValue<Field extends CommercialField>(members: PackagingLine[], field: Field) {
  const first = members[0][field];
  return members.every(row => row[field] === first) ? first : undefined;
}

export function updateTerms(members: PackagingLine[], field: CommercialField, value: string | null) {
  for (const row of members) {
    if (field === 'supplier_id') row.supplier_id = value;
    else row[field] = value ?? '';
  }
}

const shownElsewhere = ['材质', '纸质/材质', '规格', '尺寸', '长宽尺寸', '长宽高尺寸', '颜色', '色号', '色卡'];

/** 物料名称、规格、颜色以外的属性，如印刷版本 */
export function extraAttributes(line: PackagingLine): Array<{ label: string; value: string }> {
  const [cells] = materialAttributeTable([line.source.source_snapshot]).cells;
  return [...cells].filter(([label]) => !shownElsewhere.includes(label)).map(([label, value]) => ({ label, value }));
}

export function amountText(members: PackagingLine[]): string {
  const amounts = members.map(member => scaledProduct(member.actual_purchase_quantity, member.unit_price));
  if (amounts.every(value => value === null)) return '—';
  return formatScaled(amounts.reduce<bigint>((sum, value) => sum + (value ?? 0n), 0n));
}
