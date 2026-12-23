import type { AxiosResponse } from 'axios'

import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type {
  PaginatedWorkshopConfig,
  EditableResourceKind,
  ResourceKind,
  VersionedWorkshopConfig,
  WorkshopConfigInput,
  WorkshopConfigQuery,
  WorkshopConfigRecord,
  WorkshopConfigSummary,
  WorkshopEmployeeOptions,
} from '@/types/workshopConfig'

const basePath = '/api/v1/workshop-config/'

export async function fetchWorkshopEmployeeOptions(): Promise<WorkshopEmployeeOptions> {
  const { data } = await apiClient.get<DataResponse<WorkshopEmployeeOptions>>(`${basePath}employees/options/`)
  return data.data
}

export async function deleteWorkshopEmployee(id: string, etag: string): Promise<void> {
  await apiClient.delete(`${basePath}employees/${encodeURIComponent(id)}/`, { headers: { 'If-Match': etag } })
}

/** 直接填姓名添加，给不用企业微信的人；只在本车间出现 */
export async function addLocalEmployee(workshop: string, name: string): Promise<void> {
  await apiClient.post(`${basePath}employees/`, { workshop, name })
}

/** 从本车间名单移除或恢复，不改员工档案 */
export async function setRosterHidden(id: string, hidden: boolean): Promise<void> {
  await apiClient.post(`${basePath}employees/${encodeURIComponent(id)}/roster/`, { hidden })
}

export async function deleteWorkshopOperation(id: string, etag: string): Promise<void> {
  await apiClient.delete(`${basePath}operations/${encodeURIComponent(id)}/`, { headers: { 'If-Match': etag } })
}

function resourcePath(kind: ResourceKind): string {
  return `${basePath}${kind}/`
}

export function buildWorkshopConfigQuery(
  kind: ResourceKind,
  query: WorkshopConfigQuery,
): WorkshopConfigQuery {
  if (kind !== 'employees') return query
  return { position_state: 'ROLE_ALL', ...query }
}

function versioned<T extends WorkshopConfigRecord>(
  response: AxiosResponse<DataResponse<T>>,
): VersionedWorkshopConfig<T> {
  return {
    data: response.data.data,
    etag: typeof response.headers.etag === 'string' ? response.headers.etag : '',
  }
}

export async function fetchWorkshopConfigList<T extends WorkshopConfigRecord>(
  kind: ResourceKind,
  query: WorkshopConfigQuery,
): Promise<PaginatedWorkshopConfig<T>> {
  const { data } = await apiClient.get<PaginatedWorkshopConfig<T>>(resourcePath(kind), { params: buildWorkshopConfigQuery(kind, query) })
  return data
}

export async function fetchWorkshopConfigDetail<T extends WorkshopConfigRecord>(
  kind: ResourceKind,
  id: string,
): Promise<VersionedWorkshopConfig<T>> {
  const response = await apiClient.get<DataResponse<T>>(`${resourcePath(kind)}${encodeURIComponent(id)}/`)
  return versioned(response)
}

export async function fetchWorkshopConfigSummary(
  kind: ResourceKind,
): Promise<WorkshopConfigSummary> {
  const { data } = await apiClient.get<DataResponse<WorkshopConfigSummary>>(`${resourcePath(kind)}summary/`)
  return data.data
}

export async function createWorkshopConfig<T extends WorkshopConfigRecord>(
  kind: EditableResourceKind,
  payload: WorkshopConfigInput,
): Promise<VersionedWorkshopConfig<T>> {
  const response = await apiClient.post<DataResponse<T>>(resourcePath(kind), payload)
  return versioned(response)
}

export async function copyOperationScheme(craft: string, sourceName: string, targetName: string): Promise<void> {
  await apiClient.post(`${resourcePath('operations')}copy-scheme/`, {
    craft, source_name: sourceName, target_name: targetName,
  })
}

export async function updateWorkshopConfig<T extends WorkshopConfigRecord>(
  kind: EditableResourceKind,
  id: string,
  payload: Partial<WorkshopConfigInput>,
  etag: string,
): Promise<VersionedWorkshopConfig<T>> {
  const response = await apiClient.patch<DataResponse<T>>(
    `${resourcePath(kind)}${encodeURIComponent(id)}/`,
    payload,
    { headers: { 'If-Match': etag } },
  )
  return versioned(response)
}
