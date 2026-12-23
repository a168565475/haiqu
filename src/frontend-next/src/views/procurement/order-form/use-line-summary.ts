import { computed } from 'vue';
import { formatScaled } from '../purchaseAmounts';
import { isExplicitZeroPrice } from '../purchaseSetPricing';
import { hasPurchasePrice, isPositiveDecimal } from './line-quantity';
import type { FormState } from './use-form-state';
import type { LineQuantity } from './use-line-quantity';

/** 本次计入的行、供应商和合计 */
export function useLineSummary(state: FormState, quantity: LineQuantity) {
  const { isBatchMode, lines, options, source, supplierBatchReview } = state;
  const { effectivePurchaseQuantity, pricedAmount, isLineComplete } = quantity;

  const selectedLines = computed(() =>
    isBatchMode.value
      ? lines.value.filter(
          line =>
            isPositiveDecimal(line.required_quantity || '') &&
            isPositiveDecimal(effectivePurchaseQuantity(line)) &&
            (line.set_pricing || !isExplicitZeroPrice(line.unit_price))
        )
      : lines.value
  );
  const confirmationLines = computed(() =>
    isBatchMode.value ? selectedLines.value.filter(hasPurchasePrice) : selectedLines.value
  );
  const selectedSupplierCount = computed(
    () => new Set(selectedLines.value.map(line => line.supplier_id).filter(Boolean)).size
  );
  const supplierBatchOptions = computed(() => {
    const counts = new Map<string, number>();
    for (const line of selectedLines.value) {
      if (line.supplier_id) counts.set(line.supplier_id, (counts.get(line.supplier_id) ?? 0) + 1);
    }
    return options.value.suppliers
      .filter(supplier => counts.has(supplier.id))
      .map(supplier => ({ id: supplier.id, name: supplier.supplier_name, count: counts.get(supplier.id)! }));
  });
  const completeLineCount = computed(() => selectedLines.value.filter(isLineComplete).length);
  const isPreviewMode = computed(() => Boolean(source.value && !source.value.can_create && lines.value.length));

  /** 任一行算不出金额就不给合计，避免显示偏小的数 */
  const totalAmount = computed(() => {
    const amounts = selectedLines.value.map(pricedAmount);
    if (!amounts.length || amounts.includes(null)) return '待计算';
    let total = 0n;
    for (const amount of amounts) {
      if (amount !== null) total += amount;
    }
    return formatScaled(total);
  });

  const reviewedPurchaseLines = computed(() => (supplierBatchReview.value?.lines ?? []).filter(hasPurchasePrice));
  const reviewedPurchaseTotal = computed(() =>
    formatScaled(reviewedPurchaseLines.value.reduce((total, line) => total + (pricedAmount(line) ?? 0n), 0n))
  );

  return {
    selectedLines,
    confirmationLines,
    selectedSupplierCount,
    supplierBatchOptions,
    completeLineCount,
    isPreviewMode,
    totalAmount,
    reviewedPurchaseLines,
    reviewedPurchaseTotal
  };
}

export type LineSummary = ReturnType<typeof useLineSummary>;
