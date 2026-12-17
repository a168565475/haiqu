import type { FinishedReceiptPreview, PendingFinishedReceipt } from '@/types/finishedReceipts'
import { validProductionDate } from '@/utils/reporting'

export const receiptUuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
export function positiveReceiptQuantity(value: string): number | null {
  if (!/^\d+$/.test(value)) return null
  const number = Number(value)
  return Number.isSafeInteger(number) && number > 0 ? number : null
}
export function formatReceiptQuantity(value: string, previous: string): string {
  return /^\d*$/.test(value) ? value : previous
}
export function receiptBlocker(preview: FinishedReceiptPreview): string {
  if (!preview.reporting_basis_ready) return '装配工序或有效工价明细未完整设置，请先完善报工依据。'
  if (preview.reported_minimum === 0) return '装配工序尚未全部报工，当前可入库为 0。'
  if (preview.remaining_receivable === 0) return '当前可入库额度已用完，请核对已有入库单和装配报工进度。'
  return ''
}
export function validateFinishedReceipt(
  preview: FinishedReceiptPreview, values: { quantity: string; date: string },
): string {
  const blocked = receiptBlocker(preview)
  if (blocked) return blocked
  const quantity = positiveReceiptQuantity(values.quantity)
  if (quantity === null) return '入库数量必须为正整数，且不能超过安全整数范围。'
  if (quantity > preview.remaining_receivable) return `剩余可入库 ${preview.remaining_receivable} ${preview.unit_name}，不能超量。`
  if (!validProductionDate(values.date)) return '请选择有效的收货日期。'
  return ''
}
export function parsePendingFinishedReceipt(raw: string, planId: string): PendingFinishedReceipt {
  let value: Partial<PendingFinishedReceipt> | null
  try { value = JSON.parse(raw) as Partial<PendingFinishedReceipt> | null }
  catch { throw new Error('原提交记录无法读取，已保留并暂停提交，请联系管理员核对。') }
  const payload = value?.payload
  if (!value || typeof value.etag !== 'string' || !value.etag || !payload
    || typeof payload.request_id !== 'string' || !receiptUuid.test(payload.request_id)
    || payload.schedule_product_id !== planId
    || typeof payload.receipt_date !== 'string' || !validProductionDate(payload.receipt_date)) {
    throw new Error('原提交记录无法读取，已保留并暂停提交，请联系管理员核对。')
  }
  if ('lines' in payload) {
    const lines = payload.lines
    if (!Array.isArray(lines) || !lines.length
      || !lines.every(line => receiptUuid.test(line?.schedule_product_id) && Number.isSafeInteger(line.received_quantity) && line.received_quantity > 0)
      || new Set(lines.map(line => line.schedule_product_id)).size !== lines.length) {
      throw new Error('原提交记录无法读取，已保留并暂停提交，请联系管理员核对。')
    }
  } else if ((payload.location_id !== undefined && (typeof payload.location_id !== 'string' || !receiptUuid.test(payload.location_id)))
    || !Number.isSafeInteger(payload.received_quantity) || payload.received_quantity <= 0
    || (payload.quantity_per_box != null && (!Number.isSafeInteger(payload.quantity_per_box) || payload.quantity_per_box <= 0))
    || (payload.actual_color !== undefined && (typeof payload.actual_color !== 'string' || payload.actual_color.length > 200))
    || (payload.remark !== undefined && (typeof payload.remark !== 'string' || payload.remark.length > 3000))) {
    throw new Error('原提交记录无法读取，已保留并暂停提交，请联系管理员核对。')
  }
  return value as PendingFinishedReceipt
}
export function receiptFailureIsDefinitive(error: unknown): boolean {
  const response = (error as { response?: { status?: number; data?: { error?: { code?: string } } } })?.response
  return [400, 412, 428].includes(response?.status ?? 0)
    || response?.status === 409 && ['CONFLICT', 'RECEIPT_REQUEST_DELETED', 'DATABASE_MIGRATION_REQUIRED'].includes(response.data?.error?.code ?? '')
}
