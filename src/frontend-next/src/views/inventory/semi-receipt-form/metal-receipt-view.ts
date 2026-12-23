import { isAxiosError } from 'axios';
import type { MetalReceiptLine, MetalReceiptPayload } from '@/types/internalReceipt';

export interface ReceiptRow extends MetalReceiptLine {
  id: string;
  part: string;
  material: string;
  spec: string;
  thickness: string;
  length: string;
  color: string;
  issued: string;
  sent: string;
  reserved: string;
  quantity: string;
}

export interface PendingReceipt {
  payload: MetalReceiptPayload;
  etag: string;
  conflict?: boolean;
}

export function format(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString('zh-CN', { maximumFractionDigits: 8 }) : '—';
}

export function wholeQuantity(value: string): number | null {
  const text = value.trim();
  if (!text) return 0;
  const number = Number(text);
  return /^\d+$/.test(text) && Number.isSafeInteger(number) ? number : null;
}

export function capacity(row: MetalReceiptLine): number {
  const value = Number(row.metal_processing.can_receive);
  return row.metal_processing.basis_ready && Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

export function missingReason(row: MetalReceiptLine): string {
  return row.metal_processing.blockers.join('；') || '加工数量依据不完整，请先核对工价方案、原料投入和报工记录。';
}

export function errorText(cause: unknown, fallback: string): string {
  if (isAxiosError(cause)) {
    const body = cause.response?.data as { error?: { message?: string }; detail?: string } | undefined;
    if (body?.error?.message) return body.error.message;
    return typeof body?.detail === 'string' ? body.detail : fallback;
  }
  return cause instanceof Error ? cause.message : fallback;
}

export function receiptRow(line: MetalReceiptLine, quantity: string): ReceiptRow {
  const { attributes, metal_processing: processing } = line;
  return {
    ...line,
    id: line.bom_line_id,
    part: attributes.part_name,
    material: attributes.material,
    spec: line.specification || attributes.specification || '—',
    thickness: attributes.tube_thickness || '—',
    length: String(attributes.cutting_length_mm ?? '—'),
    color: attributes.color || '—',
    issued: processing.issued,
    sent: processing.dispatched,
    reserved: processing.reserved,
    quantity
  };
}

/** 整单入库时各款原料颜色混在一起，不单列颜色 */
export function metalColumns(wholeTask: boolean, usageUnit: string) {
  return [
    { key: 'part', label: '部位', width: 100 },
    { key: 'material', label: '材质', width: 70 },
    { key: 'spec', label: '规格', width: 130 },
    { key: 'thickness', label: '厚度 mm', width: 76 },
    { key: 'length', label: '切割长度 mm', width: 104 },
    ...(wholeTask ? [] : [{ key: 'color', label: '原料颜色', width: 85 }]),
    { key: 'usage', label: usageUnit ? `单耗 支/${usageUnit}` : '单耗', width: 90, num: true },
    { key: 'required', label: '订单需求', width: 84, num: true },
    { key: 'issued', label: '实领投入', width: 84, num: true },
    { key: 'minimum', label: '最低报工', width: 100, num: true },
    { key: 'received', label: '已入库', width: 76, num: true },
    { key: 'sent', label: '已直发', width: 76, num: true },
    { key: 'reserved', label: '待发预留', width: 84, num: true },
    { key: 'available', label: '可入库', width: 84, num: true },
    { key: 'quantity', label: '本次入库（支）', width: 232 }
  ];
}

export function confirmColumns(wholeTask: boolean) {
  return [
    { key: 'part', label: '部位', width: 120 },
    { key: 'spec', label: '规格', width: 150 },
    { key: 'thickness', label: '厚度 mm', width: 90 },
    { key: 'length', label: '切割长度 mm', width: 120 },
    ...(wholeTask ? [] : [{ key: 'color', label: '原料颜色', width: 120 }]),
    { key: 'available', label: '本次可入（支）', width: 120, num: true },
    { key: 'quantity', label: '本次入库（支）', width: 130, num: true }
  ];
}

function validLine(line: MetalReceiptPayload['lines'][number]) {
  const quantity: unknown = line.quantity;
  if (typeof line.bom_line_id !== 'string') return false;
  if (typeof quantity === 'string') return (wholeQuantity(quantity) || 0) > 0;
  return typeof quantity === 'number' && Number.isSafeInteger(quantity) && quantity > 0;
}

/** 浏览器里留存的待核对请求必须完整，缺一项都不能拿去重发 */
export function validPending(original: PendingReceipt, needZone: boolean) {
  const payload = original?.payload;
  if (!payload || typeof original.etag !== 'string' || !original.etag || payload.plan_category !== 'METAL')
    return false;
  const texts = [payload.request_id, payload.receipt_date];
  if (needZone || payload.zone_id !== undefined) texts.push(payload.zone_id as string);
  if (!texts.every(value => typeof value === 'string' && value.length > 0)) return false;
  if (typeof payload.remark !== 'string' || !Array.isArray(payload.lines) || !payload.lines.length) return false;
  return payload.lines.every(validLine);
}
