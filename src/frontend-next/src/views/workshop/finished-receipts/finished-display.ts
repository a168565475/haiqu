import { formatQuantity } from '@/utils/format';
import type { StatusTone } from '@/components/list/status-tone';
import type { FinishedRecord } from '@/types/finishedReceipts';

export function statusTag(row: FinishedRecord): { label: string; tone: StatusTone } {
  return row.status === 'PENDING' ? { label: '待入库', tone: 'waiting' } : { label: '已入库', tone: 'done' };
}

/** 一行合并了几种单位时后端不给合计，按单位逐个列出 */
export function quantity(row: FinishedRecord): string {
  if (row.received_quantity !== null && row.received_quantity !== undefined) {
    return formatQuantity(row.received_quantity, row.unit_name);
  }
  return (
    Object.entries(row.quantity_totals || {})
      .map(([unit, count]) => formatQuantity(count, unit))
      .join('、') || '—'
  );
}

export function batchProduct(item: FinishedRecord) {
  return {
    name: item.product_name_snapshot,
    color: item.actual_color || '—',
    specification: item.specification_snapshot,
    material: item.material_snapshot || '',
    quantity: quantity(item),
    voucher: item.receipt_number
  };
}

/** 同批多单时悬停显示全部单号 */
export const receiptNumbers = (row: FinishedRecord) =>
  row.batch_items?.map(item => item.receipt_number).join('、') || row.receipt_number;

export const locationText = (row: FinishedRecord) => row.location_number || (row.status === 'PENDING' ? '待分配' : '—');

export const warehouseText = (row: FinishedRecord) =>
  [row.warehouse_name, row.zone_name].filter(Boolean).join(' / ') || '—';

export function recordFacts(detail: FinishedRecord) {
  const taskNumber = detail.task_number_snapshot;
  return [
    // 没有任务单号时标题显示入库单号，这里说明任务单号为空
    taskNumber ? { label: '入库单号', value: detail.receipt_number } : { label: '生产任务单号', value: '' },
    // 不在任务单里的，标题就是原单号，没有装配计划
    ...(detail.source_type === 'OFF_TASK'
      ? []
      : [
          { label: '订单号', value: detail.order_number_snapshot },
          { label: '装配计划', value: detail.schedule_number }
        ]),
    { label: '收货日期', value: detail.receipt_date },
    { label: '成品仓 / 库区', value: warehouseText(detail) },
    { label: '库位', value: locationText(detail) },
    { label: '入库人', value: detail.received_by_name },
    // 装配入库没有供应商，只有仓库登记的生产入库可能有
    ...(detail.supplier_name ? [{ label: '供应商', value: detail.supplier_name }] : []),
    { label: '备注', value: detail.remark }
  ];
}

const calculated = (value: number | null | undefined, unit: string) =>
  value === null || value === undefined ? '未计算' : `${formatQuantity(value)} ${unit}`;

export function packagingFacts(detail: FinishedRecord) {
  return [
    { label: '每箱数量', value: calculated(detail.quantity_per_box, `${detail.unit_name}/箱`) },
    { label: '整箱数', value: calculated(detail.box_count, '箱') },
    { label: '尾数', value: calculated(detail.tail_quantity, detail.unit_name) },
    { label: '占用箱位', value: calculated(detail.occupied_box_slots, '箱位') }
  ];
}

/** 本单入库前后累计；后端没有给出累计时不显示 */
export function receivedSummary(detail: FinishedRecord): string {
  if (detail.received_after === null || detail.received_after === undefined) return '';
  const amount = (value: number | null) => formatQuantity(value, detail.unit_name);
  return `本单入库前 ${amount(detail.received_before)}，本次 ${amount(detail.received_quantity)}，入库后累计 ${amount(detail.received_after)}；该订单产品上限 ${amount(detail.maximum_receivable)}。`;
}
