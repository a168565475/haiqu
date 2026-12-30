import type { StatusTone } from '@/components/list/status-tone';
import type { InvoiceState, OrderDetail, Payment, PaymentStatus } from '@/types/businessPurchasing';
import type { Signature } from './sign-row.vue';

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

/** 看合同的大窗口：两边各留 100，右下角的助手才不会盖住按钮 */
export const wideWindow = () => Math.min(window.innerWidth - 200, 1240);

export const paymentTermOf = (order: Pick<OrderDetail, 'payment_term' | 'payment_text' | 'row'>) =>
  (order.payment_term === 'OTHER' ? order.payment_text : order.row.payment_label) || '—';

/** 付款单的签批栏：申请、一级一级批、付款 */
export function signatures(payment: Payment): Signature[] {
  const SAID = { done: '同意', rejected: '退回', now: '等审批', later: '' };
  const paid: Pick<Signature, 'state' | 'said'> = { state: 'later', said: '' };
  if (payment.status === 'APPROVED') Object.assign(paid, { state: 'now', said: '等付款' });
  if (payment.paid_on) Object.assign(paid, { state: 'done', said: '已付' });
  return [
    { title: '申请', who: payment.applied_by, state: 'done', said: '提交', at: payment.applied_at },
    ...payment.steps.map(step => ({
      title: '审批',
      who: step.who.join('、') || '没设人',
      state: step.state,
      said: payment.status === 'WITHDRAWN' && step.state === 'now' ? '' : SAID[step.state],
      at: step.at
    })),
    { title: '付款', who: payment.paid_by || payment.cashiers.join('、'), at: payment.paid_on, ...paid }
  ];
}
