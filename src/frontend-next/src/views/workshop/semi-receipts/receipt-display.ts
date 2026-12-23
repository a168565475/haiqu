import { formatQuantity } from '@/utils/format';
import type { StatusTone } from '@/components/list/status-tone';
import type { ReceiptAttributes, SemiReceiptLine, SemiReceiptRecord } from '@/types/internalReceipt';

export const specification = (value: ReceiptAttributes) =>
  value.specification || (value.tube_diameter ? `${value.tube_diameter} × ${value.cutting_length_mm}mm` : '—');

export function statusTag(row: SemiReceiptRecord): { label: string; tone: StatusTone } {
  return row.status === 'PENDING' ? { label: '待入库', tone: 'waiting' } : { label: '已入库', tone: 'done' };
}

/** 一单有几种单位时逐个列出，不相加 */
export function rowQuantity(row: SemiReceiptRecord): string {
  const totals = row.quantity_totals ?? [];
  if (totals.length > 1) return totals.map(item => formatQuantity(item.quantity, item.unit)).join('、');
  return formatQuantity(row.quantity, row.unit);
}

/** 详情里的本次数量：单条明细以来源单据登记的实收数量为准 */
export function detailQuantity(row: SemiReceiptRecord): string {
  if ((row.quantity_totals?.length ?? 0) > 1 || (row.lines?.length ?? 0) > 1) return rowQuantity(row);
  const source = row.source_detail;
  return formatQuantity(source?.received_quantity || row.quantity, source?.output_unit || row.unit);
}

export function batchProduct(item: SemiReceiptRecord) {
  return {
    name: item.product,
    color: item.product_color || '—',
    material: item.attributes.material || '—',
    specification: specification(item.attributes),
    quantity: rowQuantity(item),
    voucher: item.receipt_number
  };
}

/** 同批多单时悬停显示全部单号 */
export const receiptNumbers = (row: SemiReceiptRecord) =>
  row.batch_items?.map(item => item.receipt_number).join('、') || row.receipt_number;

/** 没有逐条明细的旧单据，用单据本身当作唯一一条 */
export const detailLines = (detail: SemiReceiptRecord): SemiReceiptLine[] =>
  detail.lines?.length ? detail.lines : [detail];

export function detailFacts(detail: SemiReceiptRecord) {
  const batches = detail.batch_items ?? [];
  const placement = detail.status === 'PENDING' && !detail.zone ? '待仓库分配' : `${detail.warehouse} / ${detail.zone}`;
  return [
    batches.length
      ? { label: '本次入库', value: `${batches.length} 款色 · ${detailQuantity(detail)}` }
      : { label: '入库单号', value: detail.receipt_number },
    { label: '产品', value: detail.product },
    { label: '厂内工序', value: detail.source_detail?.workshop || detail.source_detail?.factory },
    { label: '入库日期', value: detail.receipt_date },
    ...(batches.length ? [] : [{ label: '材料仓 / 库区', value: placement }]),
    { label: '入库人', value: detail.actor }
  ];
}
