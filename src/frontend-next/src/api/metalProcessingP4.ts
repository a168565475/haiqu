import type { AxiosResponse } from 'axios'

import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type { Paginated } from '@/types/outsourcing'
import type { P4Source } from '@/types/metalProcessingP4'
import { createClientUuid } from '@/utils/clientUuid'

const sourcePath = '/api/v1/metal-processing-sources/'

function data<T>(response: AxiosResponse<DataResponse<T>>): T {
  return response.data.data
}

export function newP4RequestId(): string {
  return createClientUuid()
}

export async function fetchP4Sources(params: Record<string, unknown> = {}): Promise<Paginated<P4Source>> {
  const response = await apiClient.get<Paginated<P4Source>>(sourcePath, { params })
  return response.data
}

export async function fetchP4Source(id: string): Promise<P4Source> {
  return data(await apiClient.get<DataResponse<P4Source>>(`${sourcePath}${encodeURIComponent(id)}/`))
}

export async function fetchP4SourceClosurePreview(id: string): Promise<P4Source> {
  return data(await apiClient.get<DataResponse<P4Source>>(`${sourcePath}${encodeURIComponent(id)}/closure-preview/`))
}

export async function registerP4SourceCompletion(
  id: string,
  payload: { request_id: string; good_pieces: number; completion_date: string },
  etag: string,
): Promise<P4Source> {
  return data(await apiClient.post<DataResponse<P4Source>>(`${sourcePath}${encodeURIComponent(id)}/completions/`, payload, { headers: { 'If-Match': etag } }))
}

export async function closeP4Source(
  id: string,
  payload: { request_id: string; remark: string },
  etag: string,
): Promise<P4Source> {
  return data(await apiClient.post<DataResponse<P4Source>>(`${sourcePath}${encodeURIComponent(id)}/close/`, payload, { headers: { 'If-Match': etag } }))
}
