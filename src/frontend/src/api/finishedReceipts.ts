import { apiClient } from './request'
import type { AssemblyBatchPayload,AssemblyConfirmation,AssemblySubmission,AssemblyPreview,AssemblyCandidate,FinishedRecord,FinishedLocation,WarehouseReceiptBatch } from '@/types/finishedReceipts'
import type { FinishedGoodsInventoryRow } from '@/types/inventory'
const root='/api/v1/'
const assemblyRoot = root + 'assembly-finished-receipts/'
export async function confirmAssemblyReceiptBatch(items: (AssemblyConfirmation & { id: string; etag: string })[]) {
  await apiClient.post(assemblyRoot + 'confirm-batch/', { items }, { headers: { 'If-Match': items[0]!.etag }, timeout: 30000 })
}
export async function fetchAssemblyPreview(id: string, includeTask = true) {
 const params = { schedule_product_id: id, ...(includeTask ? { include_task: true } : {}) }
 return (await apiClient.get<{data: AssemblyPreview}>(assemblyRoot+'preview/', { params, timeout: 15000 })).data.data
}
export async function fetchWarehouseReceiptPreview(id: string) {
 const params = { schedule_product_id: id, include_task: true }
 return (await apiClient.get<{data: AssemblyPreview}>(assemblyRoot+'warehouse-preview/', { params, timeout: 15000 })).data.data
}
async function submitReceiptBatch(payload: AssemblyBatchPayload, etag: string, direct: boolean) {
 const options = { headers: { 'If-Match': etag }, timeout: 30000 }
 type Item = { schedule_product_id: string; receipt_number: string; id: string; status: string }
 const endpoint = direct ? 'warehouse-batch/' : 'batch/'
 const { items } = (await apiClient.post<{data: {items: Item[]}}>(assemblyRoot+endpoint, payload, options)).data.data
 if (!Array.isArray(items) || items.length !== payload.lines.length || !items.every((item, i) =>
  item?.id && item.receipt_number && item.schedule_product_id === payload.lines[i]?.schedule_product_id
  && (!direct || item.status === 'CONFIRMED'))) {
  throw new Error('入库返回结果不完整，请使用原编号核对。')
 }
 return { receipt_number: items.map(item => item.receipt_number).join('、') }
}
export function submitWarehouseReceipt(payload: WarehouseReceiptBatch, etag: string) {
 return submitReceiptBatch(payload, etag, true)
}
export async function submitAssemblyReceipt(payload: AssemblySubmission, etag: string) {
 if ('lines' in payload) return submitReceiptBatch(payload, etag, false)
 const options = { headers: { 'If-Match': etag }, timeout: 30000 }
 return (await apiClient.post<{data:{id:string;receipt_number:string;status:string;replayed:boolean}}>(assemblyRoot,payload,options)).data.data
}
export async function confirmAssemblyReceiptRecord(id:string, payload:AssemblyConfirmation, etag:string) { return (await apiClient.post<{data:{id:string;receipt_number:string;status:string;replayed:boolean}}>(root+`assembly-finished-receipts/${encodeURIComponent(id)}/confirm/`,payload,{headers:{'If-Match':etag},timeout:30000})).data.data }
export async function deleteAssemblyReceiptRecord(id:string,etag:string):Promise<void> { await apiClient.delete(root+`assembly-finished-receipts/${encodeURIComponent(id)}/`,{headers:{'If-Match':etag},timeout:30000}) }
export async function fetchAssemblyCandidates(params: { q: string; page: number; page_size: number }, direct = false) {
 const endpoint = direct ? 'warehouse-candidates/' : 'candidates/'
 return (await apiClient.get<{data:{items:AssemblyCandidate[];total:number}}>(assemblyRoot+endpoint,{params:{...params,page_by:'task'},timeout:15000})).data.data
}
export async function fetchFinishedRecords(params:Record<string,unknown>) { return (await apiClient.get<{data:{items:FinishedRecord[];total:number}}>(root+'finished-goods-records/',{params,timeout:15000})).data.data }
export async function fetchFinishedRecord(id:string) { return (await apiClient.get<{data:FinishedRecord}>(root+`finished-goods-records/${id}/`,{timeout:15000})).data.data }
export async function fetchFinishedLocations(row:FinishedGoodsInventoryRow) {
 const params={exclude_sample:true,task_number:row.task_number,product_id:row.product_id||undefined,product_catalog_id:row.product_catalog_id||undefined,product_selection_key:row.product_catalog_id?row.product_selection_key:undefined,unit_id:row.unit_id,zone_id:row.zone_id,product_number:row.product_number,product_code:row.product_code,product_name:row.product_name,item_number:row.item_number,category:row.category,specification:row.specification,actual_color:row.actual_color}
 return (await apiClient.get<{data:{items:FinishedLocation[]}}>(root+'finished-goods-records/locations/',{params,timeout:15000})).data.data.items
}
