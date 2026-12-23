import { formatQuantity } from '@/utils/format';
import type { MaterialInventorySummary, MaterialOrderPurchase } from '@/types/inventory';

const purchaseFields = {
  ordered: 'purchase_quantity',
  accepted: 'actual_inbound_quantity',
  pending: 'pending_inbound_quantity'
} as const;
export type PurchaseField = keyof typeof purchaseFields;

type Quantity = string | null | undefined;
const isMissing = (value: unknown): value is null | undefined => value === null || value === undefined;

export const numberText = (value: Quantity) => (isMissing(value) ? '待核对' : formatQuantity(value));

/** 历史五金没有实重，明确提示待核对，不能显示成 0 */
export const weightText = (value: Quantity) =>
  !isMissing(value) && /^\d+(?:\.\d+)?$/.test(value) ? `${numberText(value)} kg` : '重量待核对';

export const hasWeight = (summary: MaterialInventorySummary) => summary.measurement_kind === 'HARDWARE_WEIGHT';

/** 管材库存一律按根数 */
export const stockUnit = (summary: MaterialInventorySummary) =>
  summary.measurement_kind === 'PIPE' ? '根' : summary.unit;

export function purchaseQuantityText(
  summary: MaterialInventorySummary | null,
  row: MaterialOrderPurchase,
  field: PurchaseField
) {
  if (summary?.measurement_kind === 'PIPE') {
    const roots = row.bar_counts?.[field];
    return isMissing(roots) ? '待核对' : `${roots.toLocaleString('zh-CN')} 根`;
  }
  return `${numberText(row[purchaseFields[field]])} ${row.weight_unit ? 'kg' : row.unit}`;
}

export function availableWeightText(summary: MaterialInventorySummary) {
  // 没有单独的可用重量时，只有全部库存都可用才能沿用总重量
  const allAvailable = Number(summary.available_quantity) === Number(summary.current_quantity);
  const fallback = allAvailable ? (summary.weight_quantity_kg ?? summary.weight_quantity) : null;
  return weightText(summary.available_weight_quantity ?? fallback);
}

export function stockCards(summary: MaterialInventorySummary) {
  const weighed = hasWeight(summary);
  const unit = stockUnit(summary);
  return [
    {
      label: '当前合格库存',
      value: `${numberText(summary.current_quantity)} ${unit}`,
      weight: weighed ? weightText(summary.weight_quantity_kg ?? summary.weight_quantity) : ''
    },
    {
      label: '公共可用库存',
      value: `${numberText(summary.available_quantity)} ${unit}`,
      weight: weighed ? availableWeightText(summary) : ''
    },
    { label: '累计入库', value: `${numberText(summary.cumulative_inbound_quantity)} ${summary.unit}`, weight: '' },
    { label: '累计确认发料', value: `${numberText(summary.cumulative_issued_quantity)} ${summary.unit}`, weight: '' }
  ];
}
