import { compactDecimal } from '@/utils/compactDecimal';
import { pipeRootsFromMeters } from '@/utils/pipeQuantities';
import type { PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import { decimalParts } from '../purchaseAmounts';
import { isHardwareWeightLine } from '../purchaseWeight';
import type { PurchaseLineDraft } from './types';

export function isPositiveDecimal(value: string): boolean {
  return /^\d+(?:\.\d{1,4})?$/.test(value.trim()) && Number(value) > 0;
}

export function isNonNegativeDecimal(value: string): boolean {
  return /^\d+(?:\.\d{1,4})?$/.test(value.trim()) && Number(value) >= 0;
}

export function hasPurchasePrice(line: PurchaseLineDraft): boolean {
  return Boolean(line.set_pricing || isPositiveDecimal(line.unit_price));
}

export function isWeightPipeLine(
  line: Pick<
    PurchaseLineDraft,
    'section_type' | 'raw_bar_length_m' | 'source_unit_text' | 'suggested_purchase_weight_kg'
  >
): boolean {
  return (
    line.section_type === 'PROFILE' &&
    (String(line.source_unit_text || '').toUpperCase() === 'KG' || Boolean(line.suggested_purchase_weight_kg))
  );
}

/** 按公斤采购和计价的行：重量管材和重量五金 */
export function isWeightLine(line: PurchaseLineDraft): boolean {
  return isWeightPipeLine(line) || isHardwareWeightLine(line);
}

export function formatSuggestedQuantity(value: string | null | undefined): string {
  const text = (value || '').trim();
  if (!text) return '—';
  return /^\d+\.0+$/.test(text) ? text.replace(/\.0+$/, '') : text;
}

export function setPipePurchaseMeters(line: PurchaseLineDraft, value: string): void {
  line.actual_purchase_quantity = value;
  line.actual_bar_count = pipeRootsFromMeters(value.trim(), line.raw_bar_length_m);
}

/** 目标减已采购，用整数运算；任何一边缺失或格式不对都返回 null，不当作零 */
export function remainingPurchaseQuantity(
  target: string | number | null | undefined,
  purchased: string | null | undefined,
  roots = false
): string | null {
  const targetText = typeof target === 'number' && roots && Number.isSafeInteger(target) ? String(target) : target;
  if (typeof targetText !== 'string' || typeof purchased !== 'string') return null;
  const left = decimalParts(targetText);
  const right = decimalParts(purchased);
  if (!left || !right || (roots && (left.scale !== 0 || right.scale !== 0))) return null;
  const scale = Math.max(left.scale, right.scale);
  const remaining = left.digits * 10n ** BigInt(scale - left.scale) - right.digits * 10n ** BigInt(scale - right.scale);
  if (remaining <= 0n) return '0';
  const digits = remaining.toString().padStart(scale + 1, '0');
  return scale ? compactDecimal(`${digits.slice(0, -scale)}.${digits.slice(-scale)}`) : digits;
}

/** 后端给了剩余量就用后端的，旧数据才自己减 */
export function remainingForBatch(line: PurchaseGroupProgressLine, target: string | null | undefined): string | null {
  if (line.remaining_purchase_quantity === undefined) return remainingPurchaseQuantity(target, line.purchased_quantity);
  return line.remaining_purchase_quantity === null ? null : compactDecimal(line.remaining_purchase_quantity);
}

export function hasNoRemainingPurchase(source: PurchaseGroupProgressLine): boolean {
  return compactDecimal(source.remaining_purchase_quantity, '') === '0';
}
