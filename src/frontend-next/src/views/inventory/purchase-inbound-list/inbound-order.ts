import type { StatusTone } from '@/components/list/status-tone';
import type { RowAction } from '@/components/list/row-action';
import type { ProcurementInboundOrder, ProcurementInboundProductSummary } from '@/types/inventory';
import { formatInboundProductField } from '@/views/procurement/purchaseOrderDetailDisplay';

type ReceivingStatus = ProcurementInboundOrder['receiving_status'];
type ProductField = keyof Omit<ProcurementInboundProductSummary, 'product_line_id'>;

export const receivingStates: Record<ReceivingStatus, { label: string; tone: StatusTone }> = {
  PENDING_RECEIPT: { label: '待收货', tone: 'neutral' },
  PARTIAL_RECEIVED: { label: '部分到货', tone: 'active' },
  RECEIPT_COMPLETE: { label: '已到齐', tone: 'active' },
  COMPLETED: { label: '已完成', tone: 'done' }
};

/** 收货状态以外的筛选：按待质检批次和退货进度看 */
const progressFilters: Record<string, (row: ProcurementInboundOrder) => boolean> = {
  WAITING_RECEIPT: row => row.waiting_receipt === true,
  PENDING_QUALITY: row => row.pending_quality_count > 0,
  PENDING_PROCUREMENT_CONFIRMATION: row => row.return_status === 'QUALITY_GENERATED',
  PENDING_RETURN: row => row.return_status === 'PROCUREMENT_CONFIRMED'
};

export const statusOptions = [
  { value: 'WAITING_RECEIPT', label: '采购单没收齐' },
  ...Object.entries(receivingStates).map(([value, state]) => ({ value, label: state.label })),
  { value: 'PENDING_QUALITY', label: '有待质检批次' },
  { value: 'PENDING_PROCUREMENT_CONFIRMATION', label: '等待确认退货' },
  { value: 'PENDING_RETURN', label: '等待退货完成' }
];

export function filterByStatus(rows: ProcurementInboundOrder[], status: string) {
  if (!status) return rows;
  return rows.filter(progressFilters[status] ?? (row => row.receiving_status === status));
}

export function sourceNumber(row: ProcurementInboundOrder): string {
  return (row.source_type === 'SAMPLE' ? row.source_number : row.production_task_number) || '—';
}

export function supplierText(row: ProcurementInboundOrder): string {
  const names = row.supplier_names;
  return names.length > 1 ? `共 ${names.length} 家供应商` : names[0] || '—';
}

export function displayProductField(row: ProcurementInboundOrder, field: ProductField): string {
  return formatInboundProductField(row.product_summary ?? [], field);
}

/** 品名下面的小字：货号和规格 */
export function productNote(row: ProcurementInboundOrder): string {
  return `${displayProductField(row, 'item_number')} · ${displayProductField(row, 'specification')}`;
}

/** 进度缺失或越界时返回 null，页面显示「待核对」，不能当成 0% */
export function receiptProgress(row: ProcurementInboundOrder): number | null {
  const value = row.receipt_progress_percent;
  if (!value?.trim()) return null;
  const percent = Number(value);
  return Number.isFinite(percent) && percent >= 0 && percent <= 100 ? percent : null;
}

export function returnNote(row: ProcurementInboundOrder): string {
  if (row.return_status === 'QUALITY_GENERATED') return '等待确认退货';
  return row.return_status === 'PROCUREMENT_CONFIRMED' ? '等待退货完成' : '';
}

export function pendingQualityText(row: ProcurementInboundOrder): string {
  return row.pending_quality_count > 0 ? `${row.pending_quality_count} ${row.task_receipts ? '单' : '批'}` : '';
}

export function receivingActionLabel(row: ProcurementInboundOrder): string {
  const received = row.pending_quality_count || row.confirmed_batch_count || Number(row.received_quantity) > 0;
  return received ? '再次入库' : '办理入库';
}

export function returnActionLabel(row: ProcurementInboundOrder): string {
  if (row.task_receipts) return row.return_status === 'NONE' ? '' : '查看退货明细';
  if (row.return_status === 'QUALITY_GENERATED') return '查看品质情况';
  if (row.return_status === 'PROCUREMENT_CONFIRMED' || row.return_status === 'COMPLETED') return '查看退货明细';
  return '';
}

export function canOpenReturns(row: ProcurementInboundOrder): boolean {
  return Boolean(row.task_receipts || row.workflow_status !== 'COMPLETED') && Boolean(returnActionLabel(row));
}

/** 这张任务单还在等哪几家的货：只有一家写名字，多了写共几家，名单放在悬停提示里 */
export function pendingSupplierText(row: ProcurementInboundOrder): string {
  const names = row.pending_suppliers ?? [];
  if (names.length > 1) return `共 ${names.length} 家`;
  return names[0] || '—';
}

/** 收货本身是否还能办；账号权限由页面另行判断 */
export function acceptsReceiving(row: ProcurementInboundOrder): boolean {
  if (row.task_receipts) return Boolean(row.receiving_sections?.length);
  const returning = row.return_status === 'QUALITY_GENERATED' || row.return_status === 'PROCUREMENT_CONFIRMED';
  return row.workflow_status !== 'COMPLETED' && row.remaining_line_count > 0 && !returning;
}

/**
 * 收货是来这页的主要目的，排在查看详情前面。
 * 生产任务一张单只有一个入库按钮，各类材料进去后在一张表上收；
 * 旧的按采购单收货仍分区办理，操作键写成 receive:分区，点击后按冒号取回分区。
 */
export function rowActions(row: ProcurementInboundOrder, receivable: boolean): RowAction[] {
  const actions: RowAction[] = [];
  if (receivable) {
    if (row.task_receipts || row.source_type === 'SAMPLE') {
      actions.push({ key: 'receive', label: receivingActionLabel(row) });
    }
    if (!row.task_receipts) {
      row.receiving_sections?.forEach(section => {
        actions.push({ key: `receive:${section.id}`, label: `${section.name}入库` });
      });
    }
  }
  actions.push({ key: 'detail', label: '查看详情' });
  if (canOpenReturns(row)) actions.push({ key: 'returns', label: returnActionLabel(row) });
  return actions;
}
