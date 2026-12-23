import { pipeMeters, pipeRootsFromMeters, samplePipeSuggestedWeight } from '@/utils/pipeQuantities';
import type { PurchaseOrderDetail } from '@/types/purchaseOrder';
import { formatScaled, scaledProduct } from '../purchaseAmounts';
import { isHardwareWeightLine } from '../purchaseWeight';

export type OrderLine = PurchaseOrderDetail['lines'][number];

export function isWeightPipeLine(line: OrderLine): boolean {
  return (
    line.section_type === 'PROFILE' &&
    (String(line.source_unit_text || '').toUpperCase() === 'KG' ||
      Boolean(line.suggested_purchase_weight_kg) ||
      Boolean(line.actual_purchase_weight_kg))
  );
}

/** 按重量采购的行：管材和五金 */
export function isWeightLine(line: OrderLine): boolean {
  return isWeightPipeLine(line) || isHardwareWeightLine(line);
}

/** 按米采购的管材：界面填米数，提交根数 */
export function isMeterPipeLine(line: OrderLine): boolean {
  return Boolean(line.raw_bar_length_m) && !isWeightLine(line);
}

export function pipePurchaseMeters(line: OrderLine): string {
  return line.actual_purchase_quantity ?? pipeMeters(line.actual_bar_count, line.raw_bar_length_m);
}

export function setPipePurchaseMeters(line: OrderLine, value: string): void {
  line.actual_purchase_quantity = value;
  line.actual_bar_count = pipeRootsFromMeters(value.trim(), line.raw_bar_length_m);
}

export function pipeMeterError(line: OrderLine): string {
  const meters = pipePurchaseMeters(line).trim();
  if (!/^\d{1,14}(?:\.\d{1,4})?$/.test(meters) || Number(meters) <= 0) {
    return '实际采购米数应为大于 0、最多 4 位小数的数字。';
  }
  if (!pipeRootsFromMeters(meters, line.raw_bar_length_m)) {
    return '实际采购米数必须为每根长度的整数倍，请核对数量。';
  }
  return '';
}

/** 本行按采购单位计的数量，重量行为 kg，按米管材为米 */
export function purchaseQuantity(line: OrderLine): string | null {
  return isMeterPipeLine(line) ? pipePurchaseMeters(line) : line.actual_purchase_quantity;
}

export function purchasePriceUnit(line: OrderLine): string {
  if (isWeightLine(line)) return '元/kg';
  if (line.raw_bar_length_m) return '元/米';
  return line.source_unit_text ? `元/${line.source_unit_text}` : '元';
}

export function suggestedWeight(order: PurchaseOrderDetail, line: OrderLine): string {
  if (order.source_type === 'SAMPLE' && line.calculation_snapshot?.schema_version === 4) {
    return samplePipeSuggestedWeight(
      line.calculation_snapshot.shortage_meters,
      line.raw_bar_length_m,
      line.raw_bar_weight_kg
    );
  }
  return line.suggested_purchase_weight_kg || line.required_quantity || '';
}

/** 按套计价时整套金额只记在主件上 */
export function amountScaled(line: OrderLine): bigint | null {
  if (line.set_pricing) {
    return line.set_pricing.anchor_id === line.purchase_group_line_id
      ? scaledProduct(String(line.set_pricing.quantity), line.set_pricing.unit_price)
      : 0n;
  }
  return scaledProduct(purchaseQuantity(line) || '0', line.unit_price || '0');
}

export function lineAmount(line: OrderLine): string {
  if (line.set_pricing && line.set_pricing.anchor_id !== line.purchase_group_line_id) return '—';
  const amount = amountScaled(line);
  return amount === null ? '—' : formatScaled(amount);
}

/** 四舍五入到指定位数并去掉末尾的零；不是普通数字的原样保留，交给校验提示 */
export function formatQuantityInput(value: string | number | null | undefined, precision = 2): string | null {
  if (value === null || value === undefined || value === '') return null;
  const raw = String(value).trim();
  const matched = raw.match(/^(\d+)(?:\.(\d*))?$/);
  if (!matched) return raw;

  const factor = 10n ** BigInt(precision);
  const fraction = `${matched[2] || ''}${'0'.repeat(precision + 1)}`;
  let amount = BigInt(matched[1]) * factor + BigInt(fraction.slice(0, precision));
  if (Number(fraction[precision]) >= 5) amount += 1n;
  const fractionText = String(amount % factor)
    .padStart(precision, '0')
    .replace(/0+$/, '');
  return `${amount / factor}${fractionText ? `.${fractionText}` : ''}`;
}

export function productColor(product: PurchaseOrderDetail['product_summary'][number]): string {
  return (
    [product.color_card, product.color_name, product.color_code]
      .map(value => (value || '').trim())
      .filter(value => value && value !== '/' && value !== '-' && value !== '—')
      .join(' · ') || '—'
  );
}
