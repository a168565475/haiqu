import type { StatusTone } from '@/components/list/status-tone';
import type {
  PurchaseInboundWorkflowStatus,
  PurchaseOrderListItem,
  PurchaseOrderProductSummary,
  PurchaseOrderStatus,
  PurchaseReturnStatus
} from '@/types/purchaseOrder';
import { formatScaled, scaledProduct } from '../purchaseAmounts';

export const orderStatusTone: Record<PurchaseOrderStatus, StatusTone> = {
  DRAFT: 'neutral',
  SUBMITTED: 'active',
  PURCHASING: 'active',
  COMPLETED: 'done'
};

export const inboundStatusTone: Record<PurchaseInboundWorkflowStatus, StatusTone> = {
  NOT_STARTED: 'neutral',
  PENDING_RECEIPT: 'active',
  PARTIAL_RECEIVED: 'active',
  PENDING_QUALITY: 'waiting',
  PENDING_PROCUREMENT_CONFIRMATION: 'waiting',
  PENDING_RETURN: 'waiting',
  RETURN_RECORD_MISSING: 'danger',
  CONFIRMED: 'done',
  COMPLETED: 'done'
};

export const returnStatusOptions: Array<{ value: PurchaseReturnStatus; label: string }> = [
  { value: 'NONE', label: '无退货' },
  { value: 'QUALITY_GENERATED', label: '待确认退货' },
  { value: 'PROCUREMENT_CONFIRMED', label: '待退货完成' },
  { value: 'COMPLETED', label: '退货完成' },
  { value: 'MISSING', label: '退货记录待核对' }
];

/** 总价是四位小数，按两位显示；没有币种或金额时还没算出来 */
export function orderAmount(row: PurchaseOrderListItem): string {
  if (!row.currency_code || row.total_amount === null) return '待计算';
  const scaled = scaledProduct(row.total_amount, '1');
  return `${row.currency_code} ${scaled === null ? row.total_amount || '—' : formatScaled(scaled)}`;
}

export function orderSource(row: PurchaseOrderListItem) {
  return row.source_type === 'SAMPLE'
    ? { label: '打样单', number: row.source_number || '—' }
    : { label: '生产订单', number: row.production_task_number || '—' };
}

export function supplierProgress(row: PurchaseOrderListItem): string {
  return `${row.supplier_assigned_line_count ?? '—'}/${row.line_count} 行 · ${row.supplier_count}家`;
}

export function productField(row: PurchaseOrderListItem, field: 'specification' | 'color_name' | 'material'): string {
  return row.product_summary[0]?.[field]?.trim() || '—';
}

const colorPlaceholders = ['', '/', '-', '—'];

function productColor(product: PurchaseOrderProductSummary): string {
  return (
    [product.color_card, product.color_name, product.color_code]
      .map(value => (value || '').trim())
      .filter(value => !colorPlaceholders.includes(value))
      .join(' · ') || '—'
  );
}

export function orderProducts(row: PurchaseOrderListItem) {
  return row.product_summary.map(product => ({
    name: product.product_name,
    specification: product.specification,
    color: productColor(product),
    material: product.material
  }));
}

/** 退货流程走到哪一步，决定从列表进去看品质情况还是退货明细 */
export function returnActionLabel(row: PurchaseOrderListItem): string {
  const status = row.completion?.return_status;
  if (status === 'QUALITY_GENERATED') return '查看品质情况';
  if (status === 'PROCUREMENT_CONFIRMED' || status === 'COMPLETED') return '查看退货明细';
  return '';
}
