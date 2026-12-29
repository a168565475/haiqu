import { pipeMeters } from '@/utils/pipeQuantities';
import { isHardware, isPipe, isWeightPipe } from './receiving-line';
import type { ReceivingLine, ReceivingMode, ReceivingRow } from './receiving-line';

export function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

const textOf = (value: unknown, fallback = '') => (typeof value === 'string' ? value : fallback);
export const remarkOf = (value: unknown) => textOf(value).slice(0, 3000);

function quantityUnit(line: ReceivingLine, mode: ReceivingMode): string {
  if (line.receipt_quantity_mode === 'ROOTS') return '根';
  return mode === 'DIRECT' && (isHardware(line) || isWeightPipe(line)) ? 'kg' : line.unit;
}

/** 采购单默认带出剩余量，去掉接口小数末尾的 0 */
function initialQuantity(line: ReceivingLine): string {
  const remaining = isWeightPipe(line)
    ? (line.remaining_weight_kg ?? line.remaining_quantity)
    : line.remaining_quantity;
  const number = Number(remaining);
  if (!Number.isFinite(number)) return '';
  return number.toLocaleString('en-US', { maximumFractionDigits: 4, useGrouping: false });
}

function savedQuantityOf(saved: Record<string, unknown>): string {
  const value = saved.receivedQuantity;
  return typeof value === 'string' || typeof value === 'number' ? String(value) : '';
}

interface QuantityContext {
  mode: ReceivingMode;
  unit: string;
}

/** 草稿里的数量只有单位对得上才带回，避免把公斤当成根数 */
function restoredQuantity(
  line: ReceivingLine,
  saved: Record<string, unknown>,
  { mode, unit }: QuantityContext
): string {
  const savedQuantity = savedQuantityOf(saved);
  if (mode === 'DIRECT') {
    // 填过的（包括特意清空的）照原样带回；没填过的由页面按这家供应商还没到的数量带出
    return saved.quantityInputUnit === unit ? savedQuantity : '';
  }
  if (mode === 'SAMPLE' || saved.receivedQuantity === undefined) return initialQuantity(line);
  if (line.receipt_quantity_mode === 'ROOTS') return saved.quantityInputUnit === '根' ? savedQuantity : '';
  // 早期草稿没有记单位，米制管材当时存的是根数
  const savedInRoots = isPipe(line) && !isWeightPipe(line) && saved.quantityInputUnit === undefined;
  return savedInRoots ? pipeMeters(savedQuantity, line.raw_bar_length_m) : savedQuantity;
}

function restoredIncluded(saved: Record<string, unknown>, mode: ReceivingMode): boolean | undefined {
  // 没勾过的，由页面按带没带出数量来定
  if (mode === 'DIRECT') return typeof saved.included === 'boolean' ? saved.included : undefined;
  return mode === 'SAMPLE' || saved.included !== false;
}

/** 按最新明细重建一行，再带回草稿或刷新前填写的内容；仓库、供应商是否仍有效由调用方核对 */
export function restoreRow(line: ReceivingLine, saved: Record<string, unknown>, mode: ReceivingMode): ReceivingRow {
  const unit = quantityUnit(line, mode);
  return {
    line,
    included: restoredIncluded(saved, mode),
    supplierId: textOf(saved.supplierId, line.supplier_id ?? ''),
    quantityInputUnit: unit,
    receivedQuantity: restoredQuantity(line, saved, { mode, unit }),
    warehouseId: textOf(saved.warehouseId),
    zoneId: textOf(saved.zoneId),
    remark: remarkOf(saved.remark)
  };
}
