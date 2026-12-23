import { formatAmount, formatQuantity } from '@/utils/format';
import type { SewingTrackingQuantity, SewingTrackingRow, SewingTrackingUnitPrice } from '@/types/sewingTracking';

export interface LabeledLine {
  label: string;
  text: string;
}

const EMPTY = '—';

export function quantityText(items: SewingTrackingQuantity[]): string {
  return items
    .map(({ quantity, unit }) => {
      if (quantity === null) return unit ? `待核（${unit}）` : '待核';
      return formatQuantity(quantity, unit);
    })
    .join(' / ');
}

export function unitPriceText(prices: SewingTrackingUnitPrice[]): string {
  return prices.map(({ amount, unit }) => `${formatAmount(amount, '')} 元${unit ? `/${unit}` : ''}`).join(' / ');
}

/** 正在提醒的日期排在最前面，其余按原顺序 */
export function showDates(dates: string[], first: string | null | undefined): string {
  return (first ? [first, ...dates.filter(day => day !== first)] : dates).join(' / ');
}

function remindedDate({ reminder }: SewingTrackingRow, action: string) {
  return reminder?.action === action ? reminder.due : null;
}

const line = (label: string, text: string | null): LabeledLine => ({ label, text: text || EMPTY });

export const dispatchDates = (row: SewingTrackingRow) => [
  line('计划', showDates(row.planned_dispatch_dates, remindedDate(row, '我方待发'))),
  line('发出', row.dispatch_dates.join(' / '))
];

export const returnDates = (row: SewingTrackingRow) => [
  line('预计', showDates(row.expected_return_dates, remindedDate(row, '催回厂'))),
  line('入库', row.last_receipt_date)
];

export const sentQuantities = (row: SewingTrackingRow) => [
  line('已发', quantityText(row.sent)),
  line('未发', quantityText(row.not_sent))
];

/** 丝印点直送的数量不进我方仓库，有才列出 */
export const receivedQuantities = (row: SewingTrackingRow) => [
  line('已回', quantityText(row.received)),
  ...(row.transferred.length ? [line('直送', quantityText(row.transferred))] : []),
  line('还欠', quantityText(row.factory_remaining))
];
