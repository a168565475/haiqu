import { apiClient } from './request'
import type { ManualPayable, ManualPayableInput, ManualPayableList, ManualPayableOptions,
  ManualPricingLine, PayableReconciliationRow } from '@/types/financeManualPayables'

const manual = '/api/v1/finance/manual-payables/'
const warehouse = '/api/v1/finance/purchase-payables/'
type DocumentResponse = { data: { data: ManualPayable }; headers: Record<string, unknown> }
const document = (response: DocumentResponse) => ({ record: response.data.data, etag: String(response.headers.etag ?? '') })

export async function manualOptions() {
  return (await apiClient.get<{data: ManualPayableOptions}>(manual + 'options/')).data.data
}
export async function listManualPayables(
  page: number,
  q: string,
  signal?: AbortSignal,
  extra?: { party_type?: 'SUPPLIER' | 'FACTORY'; status?: string },
) {
  return (await apiClient.get<ManualPayableList>(manual, { params: { page, q, ...extra }, signal })).data
}
export async function getManualPayable(id: string, signal?: AbortSignal) {
  return document(await apiClient.get<{data: ManualPayable}>(manual + id + '/', { signal }))
}
export async function createManualPayable(input: ManualPayableInput) {
  return document(await apiClient.post<{data: ManualPayable}>(manual, input))
}
export async function priceManualPayable(id: string, lines: ManualPricingLine[], etag: string, confirm = false) {
  return document(await apiClient.patch<{data: ManualPayable}>(manual + id + '/', { lines, ...(confirm ? { confirm: true } : {}) }, { headers: { 'If-Match': etag } }))
}
export async function confirmManualPayable(id: string, etag: string) {
  return document(await apiClient.post<{data: ManualPayable}>(manual + id + '/confirm/', {}, { headers: { 'If-Match': etag } }))
}
export async function listPayableReconciliation(id: string, source: 'manual' | 'warehouse', signal?: AbortSignal) {
  const root = source === 'manual' ? manual : warehouse
  return (await apiClient.get<{data: PayableReconciliationRow[]}>(root + id + '/reconciliation/', { signal })).data.data
}
export async function resolvePayableReconciliation(row: PayableReconciliationRow,
  decision: 'COVER' | 'INDEPENDENT', quantity: string, amount: string, etag: string) {
  return apiClient.post(manual + row.manual_id + '/reconcile/', {
    manual_line_id: row.manual_line_id, warehouse_line_id: row.warehouse_line_id, warehouse_etag: row.warehouse_etag, decision,
    ...(decision === 'COVER' ? { quantity, amount } : {}),
  }, { headers: { 'If-Match': etag } })
}
