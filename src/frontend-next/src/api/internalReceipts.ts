import { apiClient } from './request'
import type { DirectReceiptTask, InternalReceiptResult, MetalReceiptPayload, MetalReceiptPreview, MetalReceiptSource, ReceiptPayload, ReceiptPreview, SemiReceiptRecord } from '@/types/internalReceipt'
const root = '/api/v1/semi-finished-receipts/'
export async function fetchDirectReceiptOptions(params: { search: string } | { schedule_id: string }) {
  const { data } = await apiClient.get<{ data: DirectReceiptTask[] }>(root + 'direct-options/', { params, timeout: 15000 })
  return data.data
}
export async function fetchReceiptPreview(scheduleProductId: string, category: string, direct = false) {
  const response = await apiClient.get<{ data: ReceiptPreview }>(root + (direct ? 'direct-preview/' : 'preview/'), {
    params: { schedule_product_id: scheduleProductId, plan_category: category }, timeout: 15000,
  })
  return response.data.data
}
function confirmedDirectReceipt(result: InternalReceiptResult) {
  if (result?.status !== 'CONFIRMED' || !result.receipt_id || !result.receipt_number || !result.record_ids?.length) {
    throw new Error('入库返回结果不完整，请使用原编号核对。')
  }
  return result
}
export async function confirmInternalReceipt(payload: ReceiptPayload | MetalReceiptPayload, etag: string, direct = false) {
  if ('other_products' in payload && payload.other_products?.length) {
    const products = [payload, ...payload.other_products]
    const { data } = await apiClient.post<{ data: { items: (InternalReceiptResult & { schedule_product_id: string })[] } }>(
      root + (direct ? 'direct-batch/' : 'batch/'), payload, { headers: { 'If-Match': etag }, timeout: 30000 })
    const items = data.data.items
    if (!Array.isArray(items) || items.length !== products.length || !items.every((row, index) =>
      row?.receipt_id && row.receipt_number && row.schedule_product_id === products[index]?.schedule_product_id
      && Array.isArray(row.record_ids) && ['PENDING', 'CONFIRMED'].includes(row.status))) {
      throw new Error('入库返回结果不完整，请使用原编号核对。')
    }
    if (direct) items.forEach(confirmedDirectReceipt)
    return { ...items[0]!, receipt_number: items.map(row => row.receipt_number).join('、'),
      status: items.every(row => row.status === 'CONFIRMED') ? 'CONFIRMED' : 'PENDING',
      record_ids: items.flatMap(row => row.record_ids) }
  }
  const response = await apiClient.post<{ data: InternalReceiptResult }>(direct ? root + 'direct/' : root, payload,
    { headers: { 'If-Match': etag }, timeout: 30000 })
  return direct ? confirmedDirectReceipt(response.data.data) : response.data.data
}
export async function confirmInternalReceiptBatch(items: { id: string; etag: string; zone_id: string }[]) {
  await apiClient.post(root + 'confirm-batch/', { items }, { headers: { 'If-Match': items[0]!.etag }, timeout: 30000 })
}
export async function confirmInternalReceiptRecord(id: string, etag?: string, zoneId?: string) {
  const response = await apiClient.post<{ data: InternalReceiptResult }>(`${root}${encodeURIComponent(id)}/confirm/`,
    zoneId ? { zone_id: zoneId } : undefined, { headers: etag ? { 'If-Match': etag } : undefined, timeout: 30000 })
  return response.data.data
}
export async function deleteInternalReceiptRecord(id: string, etag: string): Promise<void> {
  await apiClient.delete(`${root}${encodeURIComponent(id)}/`, { headers: { 'If-Match': etag }, timeout: 30000 })
}
export async function fetchSemiReceiptRecords(params: Record<string, unknown>) {
  const response = await apiClient.get<{ data: { items: SemiReceiptRecord[]; total: number } }>(root, { params, timeout: 15000 })
  return response.data.data
}
export async function fetchSemiReceiptRecord(id: string, direction: 'IN' | 'OUT' = 'IN') {
  const response = await apiClient.get<{ data: SemiReceiptRecord }>(`${root}${id}/`, { params: { direction }, timeout: 15000 })
  return response.data.data
}

export async function fetchMetalReceiptPreview(source: MetalReceiptSource | string, direct = false) {
  const params = typeof source === 'string' ? { schedule_product_id: source } : source
  const response = await apiClient.get<{ data: MetalReceiptPreview }>(root + (direct ? 'direct-preview/' : 'preview/'), {
    params: { ...params, plan_category: 'METAL' }, timeout: 15000,
  })
  return response.data.data
}

export async function findInternalReceipt(requestId: string, direct = false) {
  const path = direct ? 'direct-by-request' : 'by-request'
  const response = await apiClient.get<{ data: InternalReceiptResult }>(`${root}${path}/${encodeURIComponent(requestId)}/`, { timeout: 15000 })
  return direct ? confirmedDirectReceipt(response.data.data) : response.data.data
}
