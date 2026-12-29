import type { StatusTone } from '@/components/list/status-tone';
import type { InvoiceState, PaymentStatus } from '@/types/businessPurchasing';

export const paymentTone: Record<PaymentStatus, StatusTone> = {
  PENDING: 'waiting',
  APPROVED: 'active',
  PAID: 'done',
  REJECTED: 'danger',
  WITHDRAWN: 'neutral'
};
export const invoiceLabels: Record<InvoiceState, string> = {
  UNTAXED: '不含税',
  MISSING: '',
  PART: '收到一部分',
  RECEIVED: '已收到'
};
export const invoiceTone: Record<InvoiceState, StatusTone> = {
  UNTAXED: 'neutral',
  MISSING: 'neutral',
  PART: 'waiting',
  RECEIVED: 'done'
};
/** 今天，北京时间 */
export const today = () => new Date(Date.now() + 8 * 3_600_000).toISOString().slice(0, 10);
/** 12,345.60；钱在这几页统一写到分 */
export const yuan = (value: string | number | null | undefined) =>
  value === null || value === undefined || value === ''
    ? '—'
    : Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
