import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';
import { errorResponse, listErrorMessage } from '../list-error';
import { formatScaled, scaledProduct } from '../purchaseAmounts';

/** 金额是四位小数，统一显示两位；还没结算的不能显示成 0 */
export function sheetMoney(value: string | null): string {
  if (value === null) return '待结算';
  const scaled = scaledProduct(value, '1');
  return scaled === null ? '—' : `¥${formatScaled(scaled)}`;
}

export function sheetSource(row: SupplierPurchaseSheet): string {
  const order = row.content_snapshot?.order;
  const number =
    order?.source_type === 'SAMPLE' ? order.source_number : row.production_task_number || order?.production_task_number;
  return number || '—';
}

/** 自动生成采购表失败时，原因直接写在错误里，不经过接口返回 */
export function sheetErrorMessage(error: unknown, fallback: string): string {
  const ownMessage = error instanceof Error && !errorResponse(error) ? error.message : '';
  return listErrorMessage(error, ownMessage || fallback);
}
