import { formatQuantity } from '@/utils/format';
import type { StatusTone } from '@/components/list/status-tone';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { detailQuantity } from '@/views/workshop/semi-receipts/receipt-display';

export function recordStatus(row: SemiReceiptRecord, outgoing: boolean): { label: string; tone: StatusTone } {
  if (row.status === 'PENDING') return { label: '待入库', tone: 'waiting' };
  return { label: outgoing ? '已出库' : '已入库', tone: 'done' };
}

/** 领到车间的写车间，发给外面的写加工厂 */
export function outboundDestination(row: SemiReceiptRecord) {
  const factories = [...new Set(row.outbound?.lines.map(line => line.counterparty).filter(Boolean))].join('、');
  return row.outbound?.workshop || factories || '—';
}

export function outboundProducts(row: SemiReceiptRecord) {
  return (row.outbound?.products || []).map(product => ({
    ...product,
    quantity: product.totals.map(item => formatQuantity(item.quantity, item.unit)).join('、')
  }));
}

interface FactOptions {
  outgoing: boolean;
  /** 正在分配库区时，由选择框代替原来的“材料仓 / 库区” */
  placing: boolean;
}

/** 这批货从哪来、到哪去 */
function originFacts(detail: SemiReceiptRecord, outgoing: boolean) {
  const { source_detail: source, outbound } = detail;
  if (outgoing) {
    return [
      { label: '领料车间', value: outbound?.workshop },
      { label: '外发总单', value: outbound?.order_number }
    ].filter(fact => fact.value);
  }
  const maker = source?.workshop || source?.factory;
  if (detail.source === 'INTERNAL') return [{ label: '厂内工序', value: maker }];
  return [
    { label: '加工厂', value: maker },
    { label: source?.is_plan ? '委外总单' : '原外发单', value: source?.source_number }
  ];
}

function placementFacts(detail: SemiReceiptRecord, placing: boolean) {
  if (detail.outbound) return [{ label: '本次出库', value: detailQuantity(detail) }];
  if (placing || detail.batch_items?.length) return [];
  const unassigned = detail.status === 'PENDING' && !detail.zone;
  return [{ label: '材料仓 / 库区', value: unassigned ? '待仓库分配' : `${detail.warehouse} / ${detail.zone}` }];
}

export function recordFacts(detail: SemiReceiptRecord, { outgoing, placing }: FactOptions) {
  const action = outgoing ? '出库' : '入库';
  const batches = detail.batch_items?.length || 0;
  return [
    batches
      ? { label: '本次入库', value: `${batches} 款色 · ${detailQuantity(detail)}` }
      : { label: `${action}单号`, value: detail.receipt_number },
    { label: '产品', value: detail.product },
    ...originFacts(detail, outgoing),
    { label: `${action}日期`, value: detail.receipt_date },
    ...placementFacts(detail, placing),
    { label: `${action}人`, value: detail.actor }
  ];
}

/** 外发回货的实发、实收和少回；总单入库只有本次实收，不推算少回 */
export function outsourcingFacts(detail: SemiReceiptRecord) {
  const source = detail.source_detail;
  if (detail.source !== 'EXTERNAL' || source?.source_type !== 'TUBE_OUTSOURCING_RETURN') return [];
  const number = source.receipt_number || detail.receipt_number;
  if (source.is_plan) {
    return [
      { label: '入库单号', value: number },
      { label: '本次实收', value: detailQuantity(detail) }
    ];
  }
  const facts = [
    { label: '材料来源', value: source.source_kind_label },
    { label: '回货单号', value: number },
    { label: '实收数量', value: detailQuantity(detail) }
  ];
  if ((detail.lines?.length ?? 0) > 1) return facts;
  const unit = source.output_unit || detail.unit;
  return [
    ...facts,
    { label: '原料颜色', value: source.raw_color },
    { label: '喷塑颜色', value: source.spray_color || detail.attributes.color },
    { label: '实发数量', value: formatQuantity(source.dispatched_quantity || '0', unit) },
    { label: '少回数量', value: formatQuantity(source.shortage_quantity || '0', unit) },
    { label: '少回原因', value: source.shortage_reason }
  ];
}
