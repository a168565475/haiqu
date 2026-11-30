import type {
  ConsumableInboundInput, ConsumableMovement, ConsumableOption, ConsumableOutboundInput, ConsumableStock,
} from '@/types/consumables'
import type { DataResponse, PaginatedReferenceData } from '@/types/referenceData'

import { apiClient } from './request'

const root = '/api/v1/consumables/'

export async function fetchConsumableStock(page: number) {
  const { data } = await apiClient.get<PaginatedReferenceData<ConsumableStock>>(root, { params: { page } })
  return data
}

export async function fetchConsumableOptions() {
  const { data } = await apiClient.get<DataResponse<ConsumableOption[]>>(`${root}options/`)
  return data.data
}

export async function fetchConsumableMovements(id: string, page: number) {
  const { data } = await apiClient.get<PaginatedReferenceData<ConsumableMovement>>(
    `${root}${id}/movements/`, { params: { page } },
  )
  return data
}

export function receiveConsumable(payload: ConsumableInboundInput) {
  return apiClient.post<DataResponse<ConsumableMovement>>(`${root}inbound/`, payload)
}

export function issueConsumable(payload: ConsumableOutboundInput) {
  return apiClient.post<DataResponse<ConsumableMovement>>(`${root}outbound/`, payload)
}
