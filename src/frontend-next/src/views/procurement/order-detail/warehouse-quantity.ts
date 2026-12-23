import type { PurchaseOrderReadDetail, PurchaseReadLine } from '@/types/purchaseOrderReadDetail';
import { quantityTotal, quantityWithUnit } from '../purchaseOrderDetailDisplay';
import { orderedText, orderedTotal, receiptText, receiptTotal } from './order-quantity';

/** 按任务看时一条材料可能有多张采购单和直收，后端已统一换算成同一单位 */
const taskFields = [
  'demand_quantity',
  'actual_purchase_quantity',
  'received_quantity',
  'return_quantity',
  'accepted_quantity'
] as const;
const taskUnit = (line: PurchaseReadLine) => line.quantity_unit ?? line.source_unit_text;

/** 仓库看的数量：任务为 需求、采购、到货、退货、合格；采购单为 采购、到货、退货、合格 */
export function warehouseQuantities(line: PurchaseReadLine, taskReceipts: boolean): string[] {
  if (taskReceipts) return taskFields.map(field => quantityWithUnit(line[field], taskUnit(line)));
  const unit = line.receipt_quantity_mode === 'ROOTS' ? '根' : line.source_unit_text;
  const direct = line.direct_received_quantity;
  // 到货数量里已经包含直收，只注明，不再相加
  const note = direct ? `（含直收 ${quantityWithUnit(direct, unit)}）` : '';
  return [
    orderedText(line),
    receiptText(line, 'received') + note,
    receiptText(line, 'return'),
    receiptText(line, 'accepted')
  ];
}

export function warehouseTotals({ lines }: PurchaseOrderReadDetail, taskReceipts: boolean): string[] {
  if (!taskReceipts) {
    return [
      orderedTotal(lines),
      receiptTotal(lines, 'received'),
      receiptTotal(lines, 'return'),
      receiptTotal(lines, 'accepted')
    ];
  }
  const units = lines.map(line => ({ source_unit_text: taskUnit(line) }));
  return taskFields.map(field =>
    quantityTotal(
      units,
      lines.map(line => line[field])
    )
  );
}
