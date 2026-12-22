import type { AxiosResponse } from 'axios'

import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type {
  OutsourcingCraftOption,
  OutsourcingFactory,
  OutsourcingFactoryInput,
  Paginated,
  VersionedFactory,
} from '@/types/outsourcing'

const factoryPath = '/api/v1/outsourcing-factories/'

function versioned(response: AxiosResponse<DataResponse<OutsourcingFactory>>): VersionedFactory {
  return {
    data: response.data.data,
    etag: typeof response.headers.etag === 'string' ? response.headers.etag : '',
  }
}

export async function fetchOutsourcingFactories(params: Record<string, unknown>): Promise<Paginated<OutsourcingFactory>> {
  const { data } = await apiClient.get<Paginated<OutsourcingFactory>>(factoryPath, { params })
  return data
}

export async function fetchOutsourcingFactory(id: string): Promise<VersionedFactory> {
  return versioned(await apiClient.get<DataResponse<OutsourcingFactory>>(`${factoryPath}${encodeURIComponent(id)}/`))
}

export async function fetchOutsourcingFactoryOptions(): Promise<{ crafts: OutsourcingCraftOption[]; processing_types: string[] }> {
  const { data } = await apiClient.get<DataResponse<{ crafts: OutsourcingCraftOption[]; processing_types: string[] }>>(`${factoryPath}options/`)
  return data.data
}

export async function createOutsourcingFactory(payload: OutsourcingFactoryInput): Promise<VersionedFactory> {
  return versioned(await apiClient.post<DataResponse<OutsourcingFactory>>(factoryPath, payload))
}

export async function updateOutsourcingFactory(id: string, payload: OutsourcingFactoryInput, etag: string): Promise<VersionedFactory> {
  return versioned(await apiClient.patch<DataResponse<OutsourcingFactory>>(
    `${factoryPath}${encodeURIComponent(id)}/`, payload, { headers: { 'If-Match': etag } },
  ))
}

export async function disableOutsourcingFactory(id: string, etag: string): Promise<VersionedFactory> {
  return versioned(await apiClient.post<DataResponse<OutsourcingFactory>>(
    `${factoryPath}${encodeURIComponent(id)}/disable/`, {}, { headers: { 'If-Match': etag } },
  ))
}
