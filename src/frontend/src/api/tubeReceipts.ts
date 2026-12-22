import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type { TubeReceiptPreview } from '@/types/tubeReceipts'

const root = '/api/v1/tube-outsourcing-orders/'
export async function fetchTubeReceiptPreview(id: string, warehouse = false): Promise<TubeReceiptPreview> {
  const response = await apiClient.get<DataResponse<TubeReceiptPreview>>(`${root}${encodeURIComponent(id)}/receipt-preview/`, { timeout: 15000, ...(warehouse ? { params: { warehouse_stage: 'all' } } : {}) })
  return response.data.data
}
