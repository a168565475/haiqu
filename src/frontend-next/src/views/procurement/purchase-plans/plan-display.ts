import { compactDecimal } from '@/utils/compactDecimal';
import type { PurchasePlanAmount } from '@/types/purchasePlans';

export function formatAmount(value: PurchasePlanAmount | null | undefined): string {
  return value ? `${compactDecimal(value.quantity)} ${value.unit}` : '';
}

export function formatAmounts(values: PurchasePlanAmount[] | undefined): string {
  return values?.map(formatAmount).join(' / ') ?? '';
}
