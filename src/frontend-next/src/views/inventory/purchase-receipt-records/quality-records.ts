import type { StatusTone } from '@/components/list/status-tone';
import type { RowAction } from '@/components/list/row-action';
import type { PurchaseReceiptRecord, PurchaseReceiptStatus } from '@/types/inventory';
import type { OutsourcingQualityReceipt, OutsourcingQualityStatus } from '@/types/outsourcingQuality';

export type QualitySource = 'PURCHASE' | 'OUTSOURCING';
export type QualityStatus = OutsourcingQualityStatus;
export type QualityRow = PurchaseReceiptRecord | OutsourcingQualityReceipt;

export const sourceOptions: Array<{ value: QualitySource; label: string }> = [
  { value: 'PURCHASE', label: '采购入库' },
  { value: 'OUTSOURCING', label: '外发回货' }
];
export const statusOptions: Array<{ value: QualityStatus; label: string }> = [
  { value: 'PENDING', label: '待检' },
  { value: 'CHECKED', label: '已检验' }
];

const purchaseStates: Record<PurchaseReceiptStatus, { label: string; tone: StatusTone }> = {
  PENDING_QUALITY: { label: '待检', tone: 'waiting' },
  CONFIRMED: { label: '已检验', tone: 'done' },
  RETURNED: { label: '全部退货', tone: 'danger' }
};

export function rowStatus(row: QualityRow): { label: string; tone: StatusTone } {
  if ('receipt_number' in row) return purchaseStates[row.status === 'CHECKED' ? 'CONFIRMED' : 'PENDING_QUALITY'];
  return purchaseStates[row.status];
}

export function rowNumber(row: QualityRow): string {
  return 'receipt_number' in row ? row.receipt_number : row.inbound_number;
}

/** 已检验的批次只能看；待检的还要后端允许当前账号确认，能确认时排在第一个 */
export function rowActions(row: QualityRow, listed: QualityStatus): RowAction<'detail' | 'confirm'>[] {
  const confirmable =
    'receipt_number' in row
      ? row.status === 'PENDING' && row.can_confirm
      : listed === 'PENDING' && row.can_quality_confirm;
  const detail = { key: 'detail', label: '查看详情' } as const;
  return confirmable ? [{ key: 'confirm', label: '品质确认' }, detail] : [detail];
}
