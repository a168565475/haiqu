import { computed } from 'vue';
import { formatScaled } from '../purchaseAmounts';
import type { FormState } from './use-form-state';
import type { LineQuantity } from './use-line-quantity';

/** 供应商家数和合计 */
export function useLineSummary(state: FormState, quantity: LineQuantity) {
  const { lines, source } = state;
  const { pricedAmount, isLineComplete } = quantity;

  const selectedSupplierCount = computed(() => new Set(lines.value.map(line => line.supplier_id).filter(Boolean)).size);
  const completeLineCount = computed(() => lines.value.filter(isLineComplete).length);
  const isPreviewMode = computed(() => Boolean(source.value && !source.value.can_create && lines.value.length));

  /** 任一行算不出金额就不给合计，避免显示偏小的数 */
  const totalAmount = computed(() => {
    const amounts = lines.value.map(pricedAmount);
    if (!amounts.length || amounts.includes(null)) return '待计算';
    return formatScaled(amounts.reduce((total: bigint, amount) => total + (amount ?? 0n), 0n));
  });

  return { selectedSupplierCount, completeLineCount, isPreviewMode, totalAmount };
}
