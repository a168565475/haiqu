import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type { Paginated } from '@/types/outsourcing'
import type { UnifiedOutsourcingOptions, UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing'

const path = '/api/v1/unified-outsourcing-orders/'

export async function fetchUnifiedOutsourcingOrders(params: Record<string, unknown>): Promise<Paginated<UnifiedOutsourcingOrder>> {
  const { data } = await apiClient.get<Paginated<UnifiedOutsourcingOrder>>(path, { params })
  return data
}

export async function fetchUnifiedOutsourcingOptions(warehouse = false): Promise<UnifiedOutsourcingOptions> {
  const { data } = await apiClient.get<DataResponse<UnifiedOutsourcingOptions>>(`${path}options/`, warehouse ? { params: { warehouse_stage: 'all' } } : undefined)
  return data.data
}

export function unifiedOutsourcingDetailPath(row: UnifiedOutsourcingOrder, warehouse = false): string {
  const base = warehouse ? '/warehouse/outsourcing' : '/workshop/outsourcing'
  if (!warehouse && row.detail_access === 'CUT_PIECE_PRINTING') return `${base}/screen-printing/${encodeURIComponent(row.id)}`
  return `${base}/tube/${encodeURIComponent(row.id)}`
}
