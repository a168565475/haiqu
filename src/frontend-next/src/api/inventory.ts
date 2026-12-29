import type { AxiosResponse } from 'axios'
import type { FinishedStockScope } from '@/types/inventory'
import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type { DirectMaterialReceivingPayload, DirectReceivingDetails, DirectReceivingTask } from '@/types/inventory'
import type { DeliveryDetails, DeliveryPlaceResult, DeliveryReceivingPayload, DeliveryReceivingResult } from '@/types/inventory'
import type { PurchaseReceiptRecordsPage, PurchaseReceiptStatus, ReceiptRecordDetail, ReceiptRecordSource } from '@/types/inventory'
import type { EligibleMaterialLinesResponse, MaterialInventorySummary, MaterialOrderIssue, MaterialOrderPurchase, MaterialReceivingOptions, MaterialFilterOptions } from '@/types/inventory'
import type { ManualMaterialReceivingPayload, MaterialTransferPayload, MaterialTransferRecord, SampleMaterialReceivingPayload } from '@/types/inventory'
import type { EligibleMaterialLine, EligibleMaterialPurchaseOrder, FinishedGoodsOutbound, FinishedGoodsOutboundDetail, FinishedGoodsReceipt, InventoryOptions, ManualMaterialOptions, MaterialInbound, MaterialInventoryOptions, PaginatedInventory, PaginatedMaterialInventory, ProcurementInboundOrder, Warehouse, WarehouseLocation, WarehouseZone } from '@/types/inventory'

const root = '/api/v1/'
function versioned<T>(response: AxiosResponse<DataResponse<T>>) { return { data: response.data.data, etag: String(response.headers.etag || '') } }
export async function fetchFinishedGoodsInventory(params: Record<string, unknown>) { const { data } = await apiClient.get<PaginatedInventory>(`${root}finished-goods-inventory/`, { params }); return data }
export async function fetchInventoryOptions() { const { data } = await apiClient.get<DataResponse<InventoryOptions>>(`${root}finished-goods-inventory/options/`); return data.data }
function stockParams(scope?: string[] | FinishedStockScope) {
  return Array.isArray(scope) ? (scope.length ? { receipt_ids: scope.join(',') } : {}) : scope || {}
}
export async function fetchReceipts(scope?: string[] | FinishedStockScope) {
  const { data } = await apiClient.get<DataResponse<FinishedGoodsReceipt[]>>(`${root}finished-goods-inventory/receipts/`, { params: stockParams(scope) })
  return data.data
}
export async function fetchOutboundBatches(scope: string[] | FinishedStockScope) {
  const { data } = await apiClient.get<DataResponse<FinishedGoodsReceipt[]>>(`${root}finished-goods-inventory/outbound-batches/`, { params: stockParams(scope) })
  return data.data
}
export async function createFinishedGoodsOutbound(payload: Record<string, unknown>, loadingImages: File[] = []) {
  if (!loadingImages.length) {
    const { data } = await apiClient.post<DataResponse<FinishedGoodsOutboundDetail>>(`${root}finished-goods-inventory/outbounds/`, payload)
    return data.data
  }
  const form = new FormData()
  Object.entries(payload).forEach(([key, value]) => {
    if (key === 'items') form.append(key, JSON.stringify(value))
    else if (value !== undefined && value !== null) form.append(key, String(value))
  })
  loadingImages.forEach(file => form.append('loading_images', file))
  const { data } = await apiClient.post<DataResponse<FinishedGoodsOutboundDetail>>(`${root}finished-goods-inventory/outbounds/`, form, { timeout: 120000 })
  return data.data
}
export async function fetchFinishedGoodsOutbounds(params: Record<string, unknown> = {}) {
  const { data } = await apiClient.get<DataResponse<{ items: FinishedGoodsOutbound[]; total: number }>>(`${root}finished-goods-inventory/outbounds/`, { params })
  return data.data
}
export async function fetchFinishedGoodsOutbound(id: string) {
  const { data } = await apiClient.get<DataResponse<FinishedGoodsOutboundDetail>>(`${root}finished-goods-inventory/outbounds/${encodeURIComponent(id)}/`)
  return data.data
}
export async function fetchMaterialInventory(params: Record<string, unknown>) { const { data } = await apiClient.get<PaginatedMaterialInventory>(`${root}material-inventory/`, { params }); return data }
export async function fetchMaterialInventorySummary(stockItemId: string, identityKey?: string) { const { data } = await apiClient.get<DataResponse<MaterialInventorySummary>>(`${root}material-inventory/${stockItemId}/summary/`, { params: { identity_key: identityKey } }); return data.data }
export async function fetchMaterialOrderPurchases(stockItemId: string, identityKey?: string) { const { data } = await apiClient.get<DataResponse<MaterialOrderPurchase[]>>(`${root}material-inventory/${stockItemId}/order-purchases/`, { params: { identity_key: identityKey } }); return data.data }
export async function fetchMaterialOrderIssues(stockItemId: string, identityKey?: string) { const { data } = await apiClient.get<DataResponse<MaterialOrderIssue[]>>(`${root}material-inventory/${stockItemId}/order-issues/`, { params: { identity_key: identityKey } }); return data.data }
export async function fetchMaterialInventoryOptions() { const { data } = await apiClient.get<DataResponse<MaterialInventoryOptions>>(`${root}material-inventory/options/`); return data.data }
export async function fetchMaterialReceivingOptions() {
  const { data } = await apiClient.get<DataResponse<MaterialReceivingOptions>>(`${root}material-inventory/options/`, { params: { scope: 'receiving', include_catalog_semi: true } })
  return data.data
}
export async function fetchDirectReceivingTasks(search = '') {
  const { data } = await apiClient.get<DataResponse<DirectReceivingTask[]>>(`${root}material-inventory/direct-tasks/`, { params: { search } })
  return data.data
}
export async function fetchDirectReceivingLines(taskId: string, section: string) {
  return versioned(await apiClient.get<DataResponse<DirectReceivingDetails>>(`${root}material-inventory/direct-lines/`, {
    params: { production_task_id: taskId, material_section: section },
  }))
}
export async function createDirectMaterialReceiving(payload: DirectMaterialReceivingPayload, etag: string) {
  const { data } = await apiClient.post<DataResponse<MaterialInbound>>(`${root}material-inventory/direct-receivings/`, payload, {
    headers: { 'If-Match': etag }, timeout: 20000,
  })
  return data.data
}
/** 一张任务单各类别的可收材料，带每家供应商还没到的数量 */
export async function fetchDeliveryLines(taskId: string) {
  return versioned(await apiClient.get<DataResponse<DeliveryDetails>>(`${root}material-inventory/delivery-lines/`, {
    params: { production_task_id: taskId },
  }))
}
/** 收货时把几样料改成以后都放别的楼层 */
export async function moveDeliveryPlace(payload: { production_task_id: string; line_keys: string[]; zone_id: string }) {
  const { data } = await apiClient.post<DataResponse<DeliveryPlaceResult>>(`${root}material-inventory/delivery-place/`, payload)
  return data.data
}
/** 一车货一次提交：几类材料要么都入库，要么都不入库 */
export async function createDelivery(payload: DeliveryReceivingPayload, etag: string) {
  const { data } = await apiClient.post<DataResponse<DeliveryReceivingResult>>(`${root}material-inventory/deliveries/`, payload, {
    headers: { 'If-Match': etag }, timeout: 20000,
  })
  return data.data
}
export async function fetchMaterialFilterOptions() {
  const { data } = await apiClient.get<DataResponse<MaterialFilterOptions>>(`${root}material-inventory/options/`, { params: { scope: 'filters' } })
  return data.data
}
export async function fetchFinishedGoodsFilterOptions() {
  const { data } = await apiClient.get<DataResponse<MaterialReceivingOptions>>(`${root}finished-goods-inventory/options/`, { params: { scope: 'filters' } })
  return data.data
}
export async function fetchEligibleMaterialPurchaseOrders(params: Record<string, unknown> = {}) { const { data } = await apiClient.get<DataResponse<EligibleMaterialPurchaseOrder[]>>(`${root}material-inventory/eligible-purchase-orders/`, { params }); return data.data }
export async function fetchProcurementInboundOrders(params: Record<string, unknown> = {}) { const { data } = await apiClient.get<DataResponse<ProcurementInboundOrder[]>>(`${root}material-inventory/procurement-inbound-orders/`, { params }); return data.data }
export async function fetchPurchaseReceiptRecords(params: { status?: PurchaseReceiptStatus; quality?: 'PENDING' | 'CHECKED'; q?: string; page: number; page_size?: number }, signal?: AbortSignal) {
  const { data } = await apiClient.get<PurchaseReceiptRecordsPage>(`${root}material-inventory/purchase-receipt-records/`, { params, signal })
  return data
}
export async function fetchPurchaseReceiptRecord(id: string, source: ReceiptRecordSource) {
  const { data } = await apiClient.get<ReceiptRecordDetail>(`${root}material-inventory/purchase-receipt-records/${id}/`, { params: { source } })
  return data
}
export async function fetchEligibleMaterialLines(purchaseOrderId: string) { const { data } = await apiClient.get<DataResponse<EligibleMaterialLine[]>>(`${root}material-inventory/eligible-lines/`, { params: { purchase_order_id: purchaseOrderId } }); return data.data }
export async function fetchEligibleMaterialLinesWithVersion(purchaseOrderId: string, materialSection?: string) {
  const response = await apiClient.get<EligibleMaterialLinesResponse>(`${root}material-inventory/eligible-lines/`, { params: { purchase_order_id: purchaseOrderId, material_section: materialSection } })
  const name = response.data.material_section_display
  return { ...versioned(response), ...(name ? { materialSectionDisplay: name } : {}) }
}
export async function fetchManualMaterialOptions(params: Record<string, unknown> = {}) { const { data } = await apiClient.get<DataResponse<ManualMaterialOptions>>(`${root}material-inventory/manual-material-options/`, { params }); return data.data }
export async function fetchMaterialReceipts(params: Record<string, unknown> = {}) { const { data } = await apiClient.get<DataResponse<MaterialInbound[]>>(`${root}material-inventory/receipts/`, { params }); return data.data }
export async function createMaterialReceipt(payload: Record<string, unknown>) { const { data } = await apiClient.post<DataResponse<MaterialInbound>>(`${root}material-inventory/receipts/`, payload); return data.data }
export async function createMaterialBatchReceipt(payload: Record<string, unknown>) { const { data } = await apiClient.post<DataResponse<MaterialInbound>>(`${root}material-inventory/batch-receipts/`, payload); return data.data }
export async function createMaterialReceiving(payload: Record<string, unknown>) {
  const { data } = await apiClient.post<DataResponse<MaterialInbound>>(`${root}material-inventory/receivings/`, payload, { timeout: 20000 })
  return data.data
}
export async function createSampleMaterialReceiving(payload: SampleMaterialReceivingPayload, etag: string) {
  const { data } = await apiClient.post<DataResponse<MaterialInbound>>(`${root}material-inventory/sample-receivings/`, payload, { headers: { 'If-Match': etag } })
  return data.data
}
export async function createManualMaterialReceipt(payload: ManualMaterialReceivingPayload) { const { data } = await apiClient.post<DataResponse<MaterialInbound>>(`${root}material-inventory/manual-receipts/`, payload); return data.data }
export async function createMaterialTransfer(payload: MaterialTransferPayload) { const { data } = await apiClient.post<DataResponse<MaterialTransferRecord>>(`${root}material-transfers/`, payload); return data.data }
export async function fetchMaterialTransfers(params: Record<string, unknown> = {}) { const { data } = await apiClient.get<DataResponse<MaterialTransferRecord[]>>(`${root}material-transfers/`, { params }); return data.data }
export async function fetchMaterialQualityBatches(params: Record<string, unknown> = {}) { const { data } = await apiClient.get<DataResponse<MaterialInbound[]>>(`${root}material-inventory/quality-batches/`, { params }); return data.data }
export async function fetchMaterialQualityBatch(inboundId: string) { const { data } = await apiClient.get<DataResponse<MaterialInbound>>(`${root}material-inventory/quality-batches/${inboundId}/`); return data.data }
export async function confirmMaterialQuality(inboundId: string, payload: Record<string, unknown>) { const { data } = await apiClient.post<DataResponse<MaterialInbound>>(`${root}material-inventory/quality-batches/${inboundId}/confirm/`, payload); return data.data }
export async function fetchMaterialInboundDetails(params: Record<string, unknown> = {}) { const { data } = await apiClient.get<DataResponse<MaterialInbound[]>>(`${root}material-inventory/inbound-details/`, { params }); return data.data }
async function fetchAll<T>(path: string, params: Record<string, unknown>) {
  const first = await apiClient.get<{ data: T[]; meta: { total_pages: number } }>(path, { params: { page: 1, page_size: 100, ...params } })
  const pages = [first.data.data]
  for (let page = 2; page <= first.data.meta.total_pages; page += 1) {
    const response = await apiClient.get<{ data: T[] }>(path, { params: { page, page_size: 100, ...params } })
    pages.push(response.data.data)
  }
  return pages.flat()
}
export function fetchWarehouses(params: Record<string, unknown> = {}) { return fetchAll<Warehouse>(`${root}warehouses/`, params) }
export function fetchZones(params: Record<string, unknown> = {}) { return fetchAll<WarehouseZone>(`${root}warehouse-zones/`, params) }
export function fetchLocations(params: Record<string, unknown> = {}) { return fetchAll<WarehouseLocation>(`${root}warehouse-locations/`, params) }
export async function saveWarehouse(id: string | null, payload: Record<string, unknown>, etag = '') { const response = id ? await apiClient.patch<DataResponse<Warehouse>>(`${root}warehouses/${id}/`, payload, { headers: { 'If-Match': etag } }) : await apiClient.post<DataResponse<Warehouse>>(`${root}warehouses/`, payload); return versioned(response) }
export async function saveZone(id: string | null, payload: Record<string, unknown>, etag = '') { const response = id ? await apiClient.patch<DataResponse<WarehouseZone>>(`${root}warehouse-zones/${id}/`, payload, { headers: { 'If-Match': etag } }) : await apiClient.post<DataResponse<WarehouseZone>>(`${root}warehouse-zones/`, payload); return versioned(response) }
export async function saveLocation(id: string | null, payload: Record<string, unknown>, etag = '') { const response = id ? await apiClient.patch<DataResponse<WarehouseLocation>>(`${root}warehouse-locations/${id}/`, payload, { headers: { 'If-Match': etag } }) : await apiClient.post<DataResponse<WarehouseLocation>>(`${root}warehouse-locations/`, payload); return versioned(response) }
export async function fetchVersioned<T>(path: string) { return versioned(await apiClient.get<DataResponse<T>>(`${root}${path}`)) }
