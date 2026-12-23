import { apiClient } from './request'
import type { DataResponse, PaginatedReferenceData } from '@/types/referenceData'
import type { ManualPayableReview, OutsourcePayable, OutsourcePayableDetail, OutsourcePayablePricing, OutsourcePayableQuery, PayableFactoryOption } from '@/types/financeOutsourcePayables'

const root = '/api/v1/finance/outsource-payables/'

export async function fetchOutsourcePayables(params: OutsourcePayableQuery) {
  return (await apiClient.get<PaginatedReferenceData<OutsourcePayable> & { status_counts?: Partial<Record<string, number>> }>(root, { params })).data
}

export async function fetchOutsourcePayable(id: string) {
  return (await apiClient.get<DataResponse<OutsourcePayableDetail>>(`${root}${encodeURIComponent(id)}/`)).data.data
}

export async function fetchPayableFactories(q: string, craftId: string | null) {
  return (await apiClient.get<DataResponse<PayableFactoryOption[]>>(`${root}factory-options/`, { params: { q, craft_id: craftId || undefined } })).data.data
}

export async function priceOutsourcePayable(id: string, input: OutsourcePayablePricing, etag: string) {
  return (await apiClient.patch<DataResponse<OutsourcePayableDetail>>(`${root}${encodeURIComponent(id)}/pricing/`, input,
    { headers: { 'If-Match': etag } })).data.data
}

export async function confirmOutsourcePayable(id: string, etag: string) {
  return (await apiClient.post<DataResponse<OutsourcePayableDetail>>(`${root}${encodeURIComponent(id)}/confirm/`, {},
    { headers: { 'If-Match': etag } })).data.data
}

export async function reviewOutsourcePayableManualLines(id: string, manualReviews: ManualPayableReview[], etag: string) {
  return (await apiClient.patch<DataResponse<OutsourcePayableDetail>>(`${root}${encodeURIComponent(id)}/manual-review/`,
    { manual_reviews: manualReviews }, { headers: { 'If-Match': etag } })).data.data
}
