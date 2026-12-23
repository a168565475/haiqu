import type { updatePurchaseOrder } from '@/api/purchaseOrders';
import type { PurchaseOrderDetail } from '@/types/purchaseOrder';
import { isExplicitZeroPrice } from '../purchaseSetPricing';
import {
  formatQuantityInput,
  isMeterPipeLine,
  isWeightLine,
  isWeightPipeLine,
  pipeMeterError,
  purchaseQuantity
} from './order-line';
import type { OrderLine } from './order-line';

type UpdatePayload = Parameters<typeof updatePurchaseOrder>[1];

const matches = (value: string | null | undefined, pattern: RegExp) => pattern.test(value || '') && Number(value) > 0;

/** 只有采购需求的批次草稿可以跳过材料，后端规则相同 */
export function canSkipLines(order: PurchaseOrderDetail): boolean {
  return Boolean(order.purchase_group_id) && order.status === 'DRAFT';
}

/** 数量或单价明确填 0 表示本批不买，保存时移出本单。留空是漏填，仍要提示 */
export function isSkippedLine(order: PurchaseOrderDetail, line: OrderLine): boolean {
  return (
    canSkipLines(order) &&
    !line.set_pricing &&
    (isExplicitZeroPrice(purchaseQuantity(line) || '') || isExplicitZeroPrice(line.unit_price || ''))
  );
}

export const purchasedLines = (order: PurchaseOrderDetail) => order.lines.filter(line => !isSkippedLine(order, line));

function editableQuantity(order: PurchaseOrderDetail, line: OrderLine): string | null {
  if (!isWeightLine(line)) {
    // 可以跳过材料的草稿保留四位小数，避免很小的数量变成 0 后被当成不买
    const precise = line.set_pricing || line.raw_bar_length_m || canSkipLines(order);
    return formatQuantityInput(line.actual_purchase_quantity, precise ? 4 : 2);
  }
  const snapshotWeight = order.source_type === 'SAMPLE' ? line.calculation_snapshot?.actual_purchase_weight_kg : null;
  return formatQuantityInput(line.actual_purchase_weight_kg ?? line.actual_purchase_quantity ?? snapshotWeight, 4);
}

/** 接口数据转成可编辑的订单：打样没填齐的单根参数从计算快照恢复 */
export function toEditableOrder(order: PurchaseOrderDetail): PurchaseOrderDetail {
  return {
    ...order,
    lines: order.lines.map(line => ({
      ...line,
      ...(order.source_type === 'SAMPLE' && isWeightPipeLine(line)
        ? {
            raw_bar_length_m: line.raw_bar_length_m ?? line.calculation_snapshot?.raw_bar_length_m ?? null,
            raw_bar_weight_kg: line.raw_bar_weight_kg ?? line.calculation_snapshot?.raw_bar_weight_kg ?? null
          }
        : {}),
      actual_purchase_quantity: editableQuantity(order, line)
    }))
  };
}

function samplePipeProblems(line: OrderLine): string[] {
  return [
    ...(matches(line.raw_bar_length_m, /^\d{1,14}(?:\.\d{1,2})?$/) ? [] : ['有效每根长度']),
    ...(matches(line.raw_bar_weight_kg, /^\d{1,14}(?:\.\d{1,4})?$/) ? [] : ['有效每根标准重量'])
  ];
}

function lineProblems(order: PurchaseOrderDetail, line: OrderLine): string[] {
  const missing: string[] = [];
  const weightLine = isWeightLine(line);
  const rootError = isMeterPipeLine(line) ? pipeMeterError(line) : '';
  if (!line.supplier_id) missing.push('供应商');
  if (!line.delivery_date) missing.push('采购交期');
  const quantity = Number(purchaseQuantity(line) || Number.NaN);
  if (!rootError && !(Number.isFinite(quantity) && quantity > 0)) {
    missing.push(weightLine ? '实际采购重量' : '实际采购数量');
  }
  const price = Number(line.unit_price || Number.NaN);
  if (!line.set_pricing && !(Number.isFinite(price) && price >= 0)) missing.push('采购单价');
  if (!line.source_unit_text) missing.push('单位');
  if (order.source_type === 'SAMPLE' && isWeightPipeLine(line)) missing.push(...samplePipeProblems(line));
  return [
    ...(rootError ? [`第 ${line.line_number} 行：${rootError}`] : []),
    ...(missing.length ? [`第 ${line.line_number || '—'} 行缺少：${missing.join('、')}`] : [])
  ];
}

export const nothingToBuyMessage = '本批至少要采购一项材料。';

/** 确认采购前还要处理的内容 */
export function confirmationErrors(order: PurchaseOrderDetail): string[] {
  const lines = purchasedLines(order);
  const emptyMessage = order.lines.length ? nothingToBuyMessage : '采购明细为空，请返回补充明细。';
  return [
    ...(lines.length ? [] : [emptyMessage]),
    ...lines.flatMap(line => lineProblems(order, line)),
    ...(order.currency_code === 'CNY' ? [] : ['采购金额单位固定为元，当前采购订单不是人民币。'])
  ];
}

function linePayload(order: PurchaseOrderDetail, line: OrderLine): UpdatePayload['lines'][number] {
  const sample = order.source_type === 'SAMPLE';
  const weight = isWeightLine(line);
  const weightPipe = isWeightPipeLine(line);
  const meterPipe = isMeterPipeLine(line);
  return {
    id: line.id,
    supplier_id: line.supplier_id || null,
    delivery_date: line.delivery_date || null,
    // 按米管材只提交根数，米数由后端换算
    actual_purchase_quantity: meterPipe ? null : line.actual_purchase_quantity || null,
    ...(weight && !sample ? { actual_purchase_weight_kg: line.actual_purchase_quantity || null } : {}),
    ...(weightPipe ? { raw_bar_weight_kg: line.raw_bar_weight_kg || null } : {}),
    ...(meterPipe ? { actual_bar_count: line.actual_bar_count } : {}),
    ...(sample && (weightPipe || line.raw_bar_length_m) ? { raw_bar_length_m: line.raw_bar_length_m || null } : {}),
    unit_price: line.set_pricing || line.unit_price === '' ? null : line.unit_price,
    ...(line.set_pricing === undefined ? {} : { set_pricing: line.set_pricing })
  };
}

export function updatePayload(order: PurchaseOrderDetail): UpdatePayload {
  const skippedIds = order.lines.filter(line => isSkippedLine(order, line)).map(line => line.id);
  return {
    ...(order.purchase_group_id && order.status === 'DRAFT' && order.batch_type
      ? { batch_type: order.batch_type }
      : {}),
    ...(skippedIds.length ? { skipped_line_ids: skippedIds } : {}),
    lines: purchasedLines(order).map(line => linePayload(order, line))
  };
}
