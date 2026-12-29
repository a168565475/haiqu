import { compactDecimal } from '@/utils/compactDecimal';
import { materialAttributeTable } from '@/utils/materialAttributes';
import type { PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import type { PackagingLine, groupPackagingRows } from '../packagingPurchaseRows';
import { decimalParts, formatScaled, scaledProduct } from '../purchaseAmounts';

/** 表格里的一行：相同实物合并显示，members 是背后的各任务明细 */
export type PackagingRow = ReturnType<typeof groupPackagingRows>[number];
export type CommercialField = 'unit_price' | 'delivery_date' | 'supplier_id' | 'whole_total';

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
  return members.every(row => row[field] === first) ? (first ?? '') : undefined;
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

/** 按数量和按整单来回切换，两边填过的价格都留着 */
export function changePriceMode(members: PackagingLine[], wholeOrder: boolean) {
  for (const row of members) row.whole_order = wholeOrder;
}

const centsText = (cents: bigint) => `${cents / 100n}.${String(cents % 100n).padStart(2, '0')}`;

/**
 * 整单价按各任务单的数量分到分，加起来正好等于总价；除不尽的几分先给余数大的。
 * 分不开时返回原因，不能悄悄少算。
 */
export function wholePriceShares(members: PackagingLine[]): { shares: Map<string, string>; error: string } {
  const shares = new Map<string, string>();
  const total = (members[0].whole_total ?? '').trim();
  const used = members.filter(row => positive(row.actual_purchase_quantity));
  if (!total || !used.length) return { shares, error: '' };
  const material = members[0].material_name;
  if (!/^\d+(\.\d{1,2})?$/.test(total) || !positive(total)) {
    return { shares, error: `${material} 的整单价要大于 0，最多两位小数。` };
  }
  const cents = scaledProduct(total, '1', 2)!;
  const quantities = used.map(row => scaledProduct(row.actual_purchase_quantity, '1') ?? 0n);
  const sum = quantities.reduce((left, right) => left + right, 0n);
  if (!sum) return { shares, error: '' };
  const parts = used.map((row, index) => ({
    id: row.purchase_group_line_id,
    cents: (cents * quantities[index]) / sum,
    rest: (cents * quantities[index]) % sum
  }));
  let left = cents - parts.reduce((value, part) => value + part.cents, 0n);
  const byRest = [...parts].sort((first, second) => Number(second.rest - first.rest));
  for (const part of byRest) {
    if (!left) break;
    part.cents += 1n;
    left -= 1n;
  }
  if (parts.some(part => !part.cents)) return { shares, error: `${material} 的整单价太小，分不到每张任务单。` };
  for (const part of parts) shares.set(part.id, centsText(part.cents));
  return { shares, error: '' };
}

/** 一行明细的金额；按整单的用分到的那份 */
export const lineAmount = (row: PackagingLine, shares: Map<string, string>) =>
  row.whole_order
    ? scaledProduct('1', shares.get(row.purchase_group_line_id) ?? '')
    : scaledProduct(row.actual_purchase_quantity, row.unit_price);

export function amountText(members: PackagingLine[], shares: Map<string, string>): string {
  const amounts = members.map(member => lineAmount(member, shares));
  if (amounts.every(value => value === null)) return '—';
  return formatScaled(amounts.reduce<bigint>((sum, value) => sum + (value ?? 0n), 0n));
}
