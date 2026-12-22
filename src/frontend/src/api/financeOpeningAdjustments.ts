import { apiClient } from './request'
import type {
  CreatePayableAdjustmentInput,
  OpeningPayable,
  PaginatedFinanceList,
  PayableAdjustment,
} from '@/types/financeOpeningAdjustments'

const openingRoot = '/api/v1/finance/opening-payables/'
const adjustmentRoot = '/api/v1/finance/payable-adjustments/'

export async function listOpeningPayables(params: {
  page?: number
  q?: string
  party_type?: 'SUPPLIER' | 'FACTORY'
  status?: 'ACTIVE' | 'VOID'
}, signal?: AbortSignal) {
  return (await apiClient.get<PaginatedFinanceList<OpeningPayable>>(openingRoot, { params, signal })).data
}

export async function listPayableAdjustments(params: {
  page?: number
  q?: string
  party_type?: 'SUPPLIER' | 'FACTORY'
  month?: string
  status?: 'ACTIVE' | 'VOID'
}, signal?: AbortSignal) {
  return (await apiClient.get<PaginatedFinanceList<PayableAdjustment>>(adjustmentRoot, { params, signal })).data
}

export async function createPayableAdjustment(input: CreatePayableAdjustmentInput) {
  return (await apiClient.post<{ data: PayableAdjustment }>(adjustmentRoot, input)).data.data
}

export async function voidOpeningPayable(id: string, reason: string, etag: string) {
  return (await apiClient.post<{ data: OpeningPayable }>(
    `${openingRoot}${encodeURIComponent(id)}/void/`,
    { reason },
    { headers: { 'If-Match': etag } },
  )).data.data
}

export async function voidPayableAdjustment(id: string, reason: string, etag: string) {
  return (await apiClient.post<{ data: PayableAdjustment }>(
    `${adjustmentRoot}${encodeURIComponent(id)}/void/`,
    { reason },
    { headers: { 'If-Match': etag } },
  )).data.data
}
