import type { StatusTone } from '@/components/list/status-tone';
import type { Receipt, ReceiptStatus, ReceiptType } from '@/types/financeReceipts';

export const receiptTypeText = (type: ReceiptType) => (type === 'DEPOSIT' ? '订金' : '货款');

/** 收款单、对账单共用的单据状态 */
export const documentTag = (status: ReceiptStatus): { label: string; tone: StatusTone } =>
  status === 'ACTIVE' ? { label: '有效', tone: 'done' } : { label: '已作废', tone: 'neutral' };

export function receiptDeleteText(row: Receipt) {
  const note = row.receipt_type === 'DEPOSIT' ? '订金必须先删除引用它的货款。' : '引用的订金水单不随本单删除。';
  return `确定彻底删除收款单 ${row.number}？本单记录及独占水单将一并删除，无法恢复。${note}`;
}

export const receiptDeleteBlocked = '仅可删除已作废收款；订金请先删除引用它的货款。';
