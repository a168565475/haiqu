import { apiClient } from './request'
import type { DataResponse, PaginatedReferenceData } from '@/types/referenceData'
import type { OutsourcingQualityConfirmation, OutsourcingQualityDetail, OutsourcingQualityReceipt, OutsourcingQualityStatus } from '@/types/outsourcingQuality'

const path = '/api/v1/outsourcing-quality-receipts/'

export async function fetchOutsourcingQualityReceipts(params: { quality: OutsourcingQualityStatus; q: string; page: number; page_size?: number }) {
  const { data } = await apiClient.get<PaginatedReferenceData<OutsourcingQualityReceipt>>(path, { params })
  return data
}

export async function fetchOutsourcingQualityReceipt(id: string) {
  const { data } = await apiClient.get<DataResponse<OutsourcingQualityDetail>>(`${path}${encodeURIComponent(id)}/`)
  return data.data
}

export async function confirmOutsourcingQuality(id: string, lines: OutsourcingQualityConfirmation[], etag: string) {
  const { data } = await apiClient.post<DataResponse<OutsourcingQualityDetail>>(
    `${path}${encodeURIComponent(id)}/confirm/`, { lines }, { headers: { 'If-Match': etag } },
  )
  return data.data
}

export async function reopenOutsourcingQuality(id: string, etag: string) {
  const { data } = await apiClient.post<DataResponse<OutsourcingQualityDetail>>(
    `${path}${encodeURIComponent(id)}/reopen/`, {}, { headers: { 'If-Match': etag } },
  )
  return data.data
}
