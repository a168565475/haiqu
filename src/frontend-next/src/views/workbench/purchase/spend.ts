import type { PurchaseSpendCurrency, PurchaseWorkbenchSpend } from '@/types/purchaseWorkbench';

/** 全部未计价的月份没有金额，不能画成 0 */
export function trendMonths(trend: PurchaseSpendCurrency['trend'], asOf: string, divisor: number) {
  return trend
    .filter(row => row.month <= Number(asOf.slice(5, 7)))
    .map(row => ({
      ...row,
      value: row.line_count > 0 && row.line_count === row.unpriced_count ? null : Number(row.amount) / divisor
    }));
}

export type TrendMonth = ReturnType<typeof trendMonths>[number];

/** 有已计价采购的月份里金额最高的一个 */
export function highestMonth(months: TrendMonth[]): TrendMonth | undefined {
  return months
    .filter(row => row.line_count > row.unpriced_count)
    .sort((left, right) => Number(right.amount) - Number(left.amount))[0];
}

export const formatSpend = (value: number) =>
  value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** 有采购但算不出金额时的说明；能算出时为空 */
export function amountStatus(report: PurchaseWorkbenchSpend | undefined, group: PurchaseSpendCurrency | undefined) {
  if (!group?.line_count) return report?.unknown_date_count ? '暂无可归期金额' : '';
  return group.unpriced_count === group.line_count ? '本期采购尚未计价' : '';
}

export const currencyName = (currency: string) => (currency === 'CNY' ? '人民币' : currency || '币种待核对');
