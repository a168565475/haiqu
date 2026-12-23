import type { StatusTone } from '@/components/list/status-tone';
import type { ManualPayable } from '@/types/financeManualPayables';

const tags: Record<string, { label: string; tone: StatusTone }> = {
  DRAFT: { label: '待确认', tone: 'waiting' },
  CONFIRMED: { label: '待付款', tone: 'active' },
  WAITING_PAYMENT: { label: '待付款', tone: 'active' },
  PARTIALLY_PAID: { label: '部分已付', tone: 'active' },
  PAID: { label: '已结清', tone: 'done' }
};

export const manualStatusTag = (row: Pick<ManualPayable, 'status' | 'payment_status'>) =>
  tags[row.payment_status || row.status] ?? tags.DRAFT;
