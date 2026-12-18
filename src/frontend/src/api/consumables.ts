import type {
  ConsumableInboundInput, ConsumableMovement, ConsumableOptionsResponse, ConsumableOutboundInput, ConsumableStock,
} from '@/types/consumables'
import type { DataResponse, PaginatedReferenceData } from '@/types/referenceData'

import { apiClient } from './request'

const root = '/api/v1/consumables/'

export async function fetchConsumableStock(page: number) {
  const { data } = await apiClient.get<PaginatedReferenceData<ConsumableStock>>(root, { params: { page } })
  return data
}

export async function fetchConsumableOptions() {
  const { data } = await apiClient.get<ConsumableOptionsResponse>(`${root}options/`)
  return data
}

export async function fetchConsumableMovements(id: string, page: number, direction?: 'IN' | 'OUT') {
  const { data } = await apiClient.get<PaginatedReferenceData<ConsumableMovement>>(
    `${root}${id}/movements/`, { params: direction ? { page, direction } : { page } },
  )
  return data
}

export function receiveConsumable(payload: ConsumableInboundInput) {
  return apiClient.post<DataResponse<ConsumableMovement>>(`${root}inbound/`, payload)
}

export function issueConsumable(payload: ConsumableOutboundInput) {
  return apiClient.post<DataResponse<ConsumableMovement>>(`${root}outbound/`, payload)
}
