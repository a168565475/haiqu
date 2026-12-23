import type { StatusTone } from '@/components/list/status-tone';
import { outsourcePayableSources, outsourcePayableStatuses } from '@/types/financeOutsourcePayables';
import type { OutsourcePayable, OutsourcePayableStatus } from '@/types/financeOutsourcePayables';

const statusTones: Record<OutsourcePayableStatus, StatusTone> = {
  WAITING_PRICE: 'waiting',
  WAITING_FINANCE_CONFIRM: 'waiting',
  WAITING_PAYMENT: 'active',
  PARTIALLY_PAID: 'active',
  PAID: 'done',
  VOID: 'neutral'
};

export function outsourceTag(row: Pick<OutsourcePayable, 'status' | 'payment_status'>) {
  const status = row.payment_status || row.status;
  return { label: outsourcePayableStatuses[status], tone: statusTones[status] };
}

export const sourceLabel = (row: Pick<OutsourcePayable, 'source_kind'>) => outsourcePayableSources[row.source_kind];

/** 金额或数量不为零，按文字判断 */
export const hasAmount = (value: string | null | undefined) => /[1-9]/.test(value ?? '');
