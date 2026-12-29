import { apiClient } from './request'
import { planCreateBody } from './tubeOutsourcing'
import type { DataResponse } from '@/types/referenceData'
import type { SewingUnorderedTask } from '@/types/sewingOutsourcingWorkbench'
import type { TubeOptions, TubeOrderDetail, TubeOrderResult, TubePendingOrderInput, TubeSourceContext } from '@/types/tubeOutsourcing'

const path = '/api/v1/cut-piece-printing-orders/'

export async function fetchPrintOrder(id: string) {
  const { data } = await apiClient.get<DataResponse<TubeOrderDetail>>(`${path}${encodeURIComponent(id)}/`)
  return data.data
}

export async function fetchPrintOptions(forCreation = false) {
  const { data } = await apiClient.get<DataResponse<TubeOptions>>(`${path}options/`, {
    params: { category: 'screen_printing', ...(forCreation && { for_creation: true }) },
  })
  return data.data
}

/** 排产写了外发丝印、还没有丝印单的任务 */
export async function fetchUnorderedPrinting() {
  const { data } = await apiClient.get<DataResponse<{ as_of: string; tasks: SewingUnorderedTask[] }>>(`${path}unordered/`)
  return data.data
}

export async function fetchPrintSource(productLineId: string, craftId: string) {
  const { data } = await apiClient.get<DataResponse<TubeSourceContext>>(`${path}source-context/`, {
    params: { category: 'screen_printing', is_plan: true, product_line_id: productLineId, craft_id: craftId },
    timeout: 15000,
  })
  return data.data
}

export async function createPrintOrder(payload: TubePendingOrderInput) {
  const { data } = await apiClient.post<DataResponse<TubeOrderResult>>(path, planCreateBody(payload), { timeout: 30000 })
  return data.data
}

export async function findPrintOrder(requestId: string) {
  const { data } = await apiClient.get<DataResponse<TubeOrderResult>>(`${path}by-request/${encodeURIComponent(requestId)}/`, { timeout: 15000 })
  return data.data
}
