import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type { SewingMaterialOption, SewingOperation } from '@/types/sewingPlanOperations'
import type { TubeFactory, TubeOrderDetail } from '@/types/tubeOutsourcing'

const orderPath = (id: string) => '/api/v1/tube-outsourcing-orders/' + encodeURIComponent(id) + '/'

export async function fetchSewingGroupMaterials(id: string) {
  const response = await apiClient.get<DataResponse<{ material_rows: SewingMaterialOption[]; factories: TubeFactory[] }>>(orderPath(id) + 'sewing-group-materials/')
  return response.data.data
}
export async function postSewingOperation(id: string, action: SewingOperation) {
  const endpoints = { DISPATCH: 'plan-dispatch/', RECEIPT: 'plan-receipt/', CORRECTION: 'plan-record-correction/' }
  const response = await apiClient.post<DataResponse<TubeOrderDetail>>(orderPath(id) + endpoints[action.kind], action.payload,
    { timeout: 30000, headers: { 'If-Match': action.etag } })
  return response.data.data
}
