import type { PurchaseReadInboundLine, PurchaseReadLine } from '@/types/purchaseOrderReadDetail';
import { purchaseQuantityText, quantityTotal, quantityWithUnit } from '../purchaseOrderDetailDisplay';
import { isHardwareWeightLine, isKilogramUnit } from '../purchaseWeight';

export type ReceiptKind = 'received' | 'accepted' | 'return';
type ReceiptLine = PurchaseReadLine | PurchaseReadInboundLine;

const unitOf = (line: ReceiptLine) =>
  'source_unit_text_snapshot' in line ? line.source_unit_text_snapshot : line.source_unit_text;

/** 按根点收的材料：到货、合格、退货都用实点根数，价格仍按采购单位 */
function countsRoots(line: ReceiptLine): boolean {
  if ('receipt_quantity_mode' in line && line.receipt_quantity_mode === 'ROOTS') return true;
  return line.calculation_snapshot?.receipt_quantity_mode === 'ROOTS';
}

/** 按公斤采购的管材和五金取实收重量；管材缺重量时显示未知，不能拿米数顶替 */
function measuredQuantity(line: ReceiptLine, kind: ReceiptKind): unknown {
  const quantity = line[`${kind}_quantity`];
  const hardware = isHardwareWeightLine({ ...line, source_unit_text: unitOf(line) });
  if (!isKilogramUnit(unitOf(line)) || (!line.raw_bar_length_m && !hardware)) return quantity;
  return line[`${kind}_weight_kg`] ?? (hardware ? quantity : null);
}

const rootCount = (line: ReceiptLine, kind: ReceiptKind) => String(line[`${kind}_bar_count`] ?? '');

export function receiptText(line: ReceiptLine, kind: ReceiptKind): string {
  if (countsRoots(line)) return quantityWithUnit(rootCount(line, kind), '根');
  return purchaseQuantityText(
    measuredQuantity(line, kind),
    unitOf(line),
    line.raw_bar_length_m,
    line[`${kind}_bar_count`]
  );
}

export function orderedText(line: PurchaseReadLine): string {
  return purchaseQuantityText(
    line.actual_purchase_weight_kg ?? line.actual_purchase_quantity,
    line.source_unit_text,
    line.raw_bar_length_m,
    line.actual_bar_count
  );
}

function orderedQuantity(line: PurchaseReadLine): unknown {
  if (!isKilogramUnit(line.source_unit_text)) return line.actual_purchase_quantity;
  if (line.raw_bar_length_m) return line.actual_purchase_weight_kg;
  if (!isHardwareWeightLine(line)) return line.actual_purchase_quantity;
  return line.actual_purchase_weight_kg ?? line.actual_purchase_quantity;
}

const totalUnit = (line: PurchaseReadLine) => ({
  source_unit_text: isKilogramUnit(line.source_unit_text) ? 'kg' : line.source_unit_text
});

/** 单位不同或任何一行缺数量时不合计，返回 — */
export function orderedTotal(lines: PurchaseReadLine[]): string {
  return quantityTotal(lines.map(totalUnit), lines.map(orderedQuantity));
}

export function receiptTotal(lines: PurchaseReadLine[], kind: ReceiptKind): string {
  const roots = (line: PurchaseReadLine) => line.receipt_quantity_mode === 'ROOTS';
  return quantityTotal(
    lines.map(line => (roots(line) ? { source_unit_text: '根' } : totalUnit(line))),
    lines.map(line => (roots(line) ? rootCount(line, kind) : measuredQuantity(line, kind)))
  );
}
