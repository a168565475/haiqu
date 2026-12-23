import { isHardware, isWeightPipe } from './receiving-line';
import type { ReceivingLine, ReceivingMode } from './receiving-line';

/** 剩余量是现算的差值，先按四位小数收口，避免显示浮点尾数 */
export function formatNumber(value: string | number | undefined): string {
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString('zh-CN', { maximumFractionDigits: 4 }) : '—';
}

export function directQuantityText(line: ReceivingLine, value?: string): string {
  if (value === undefined || value === null || value === '') return '—';
  const measured = isWeightPipe(line) || isHardware(line) ? 'kg' : line.unit;
  return `${formatNumber(value)} ${line.receipt_quantity_mode === 'ROOTS' ? '根' : measured}`;
}

/** 供应商选项后面的小字：同一物料向这家买了多少、已收多少 */
export function supplierTotals(line: ReceivingLine, supplierId: string): string {
  const totals = line.supplier_totals?.find(item => item.supplier_id === supplierId);
  if (!totals) return '';
  const purchased = directQuantityText(line, totals.purchased_quantity);
  return `采购 ${purchased} · 已收 ${directQuantityText(line, totals.received_quantity)}`;
}

export function purchaseQuantityText(line: ReceivingLine, mode: ReceivingMode): string {
  if (mode === 'DIRECT') return directQuantityText(line, line.purchased_quantity);
  if (line.receipt_quantity_mode === 'ROOTS') return `${formatNumber(String(line.actual_bar_count))} 根`;
  return `${formatNumber(line.purchased_quantity)} ${isWeightPipe(line) ? 'kg' : line.unit}`;
}

export function receivedQuantityText(line: ReceivingLine, mode: ReceivingMode): string {
  if (mode === 'DIRECT') return directQuantityText(line, line.received_quantity);
  if (line.receipt_quantity_mode === 'ROOTS') {
    return `${formatNumber(Number(line.actual_bar_count) - Number(line.remaining_quantity))} 根`;
  }
  const weighed = isWeightPipe(line);
  const remaining = weighed ? (line.remaining_weight_kg ?? line.remaining_quantity) : line.remaining_quantity;
  return `${formatNumber(Number(line.purchased_quantity) - Number(remaining))} ${weighed ? 'kg' : line.unit}`;
}

export function remainingQuantityText(line: ReceivingLine): string {
  if (line.receipt_quantity_mode === 'ROOTS') return `${formatNumber(line.remaining_quantity)} 根`;
  if (isWeightPipe(line)) return `${formatNumber(line.remaining_weight_kg ?? line.remaining_quantity)} kg`;
  return `${formatNumber(line.remaining_quantity)} ${line.unit}`;
}

export const materialTitle = (line: ReceivingLine) => line.part_name || line.material || '未命名物料';
