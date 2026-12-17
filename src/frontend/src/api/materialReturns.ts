import { apiClient } from './request'
import type { MaterialReturnRecord, ReturnRegistration, ReturnSource, ReturnTask } from '@/types/materialReturn'
import type { DataResponse, PaginatedReferenceData } from '@/types/referenceData'

const root = '/api/v1/material-returns/'

export async function fetchMaterialReturns(params: { search: string; page: number; page_size: number }) {
  const response = await apiClient.get<PaginatedReferenceData<MaterialReturnRecord>>(root, { params })
  return response.data
}

export async function fetchReturnTasks(search: string) {
  const response = await apiClient.get<DataResponse<ReturnTask[]>>(`${root}tasks/`, { params: { search } })
  return response.data.data
}

export async function fetchReturnSources(taskId: string) {
  const response = await apiClient.get<DataResponse<ReturnSource[]>>(`${root}candidates/`, { params: { task_id: taskId, grouped: true }, timeout: 15000 })
  return { rows: response.data.data, etag: String(response.headers.etag || '') }
}

export async function registerMaterialReturn(payload: ReturnRegistration, etag: string) {
  const response = await apiClient.post<DataResponse<MaterialReturnRecord>>(root, { ...payload, grouped: true }, { headers: { 'If-Match': etag }, timeout: 30000 })
  return response.data.data
}
