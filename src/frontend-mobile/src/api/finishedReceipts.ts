import { apiClient } from '@/utils/request'
import type { FinishedReceiptBatchResult, FinishedReceiptOptions, FinishedReceiptSubmission, FinishedReceiptPreview, FinishedReceiptResult } from '@/types/finishedReceipts'
import { validProductionDate } from '@/utils/reporting'

const base = '/api/v1/assembly-finished-receipts/'
function validPreview(row: FinishedReceiptPreview) {
  if (!row?.schedule_product_id || typeof row.etag !== 'string' || !row.etag) return false
  const amounts = [row.order_quantity, row.maximum_receivable, row.received_total, row.remaining_receivable, row.order_maximum, row.reported_minimum]
  return amounts.every(value => Number.isSafeInteger(value) && value >= 0)
    && validProductionDate(row.receipt_date) && typeof row.actual_color === 'string'
    && typeof row.unit_name === 'string' && !!row.unit_name && typeof row.reporting_basis_ready === 'boolean'
    && Array.isArray(row.reporting_operations)
}
export async function fetchFinishedReceiptPreview(planId: string, signal?: AbortSignal): Promise<FinishedReceiptPreview> {
  const { data } = await apiClient.get<{ data: FinishedReceiptPreview }>(`${base}preview/`, { params: { schedule_product_id: planId, include_task: true }, signal })
  const preview = data.data
  const others = preview?.other_products ?? []
  if (preview?.schedule_product_id !== planId || !validPreview(preview)
    || !Array.isArray(others) || !others.every(validPreview)
    || new Set([planId, ...others.map(row => row.schedule_product_id)]).size !== 1 + others.length) {
    throw new Error('入库预览不完整，请重新读取并核对。')
  }
  return preview
}
export async function fetchFinishedReceiptOptions(planId: string, signal?: AbortSignal): Promise<FinishedReceiptOptions> {
  const { data } = await apiClient.get<{ data: FinishedReceiptOptions }>('/api/v1/workshop-mobile/finished-receipt-options/', { params: { schedule_product_id: planId }, signal })
  const options = data.data
  if (!options || !Array.isArray(options.warehouses) || !Array.isArray(options.zones) || !Array.isArray(options.locations)
    || !options.warehouses.every(item => item.id && typeof item.warehouse_type === 'string' && typeof item.status === 'string')
    || !options.zones.every(item => item.id && item.warehouse && typeof item.status === 'string')
    || !options.locations.every(item => item.id && item.zone && item.warehouse_id && typeof item.status === 'string'
      && (item.remaining_box_slots === null || Number.isSafeInteger(item.remaining_box_slots) && item.remaining_box_slots >= 0))) {
    throw new Error('成品库位选项不完整，请重新加载。')
  }
  return options
}
export async function createFinishedReceipt(payload: FinishedReceiptSubmission, etag: string): Promise<FinishedReceiptResult | FinishedReceiptBatchResult> {
  const config = { headers: { 'If-Match': etag }, timeout: 30000 }
  if ('lines' in payload) {
    const { data } = await apiClient.post<{ data: FinishedReceiptBatchResult }>(base + 'batch/', payload, config)
    const batch = data.data
    if (typeof batch?.replayed !== 'boolean' || !Array.isArray(batch.items) || batch.items.length !== payload.lines.length
      || !batch.items.every((row, index) => row?.id && row.schedule_product_id === payload.lines[index]?.schedule_product_id
        && typeof row.receipt_number === 'string' && row.receipt_number && ['PENDING', 'CONFIRMED'].includes(row.status))) {
      throw new Error('未收到完整入库结果，请使用原编号核对本次提交。')
    }
    return batch
  }
  const { data } = await apiClient.post<{ data: FinishedReceiptResult }>(base, payload, config)
  const result = data.data
  if (!result?.id || typeof result.receipt_number !== 'string' || !result.receipt_number
    || !['PENDING', 'CONFIRMED'].includes(result.status) || typeof result.replayed !== 'boolean') {
    throw new Error('未收到完整入库结果，请使用原编号核对本次提交。')
  }
  return result
}
