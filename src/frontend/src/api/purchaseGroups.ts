import type { AxiosResponse } from 'axios'

import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type {
  PaginatedPurchaseGroups,
  PurchaseBatchInput,
  PurchaseBatchPageConfirmationInput,
  PurchaseGroup,
  PurchaseGroupFilterOptions,
  PurchaseGroupInput,
  PurchaseGroupQuery,
  PackagingPurchaseSource,
  PackagingPurchaseSourcesPage,
  PackagingPurchaseOptions,
  PackagingRequirementInput,
  PurchaseSupplierBatchResult,
  VersionedPurchaseGroup,
} from '@/types/purchaseGroup'
import type { PurchaseOrderDetail, VersionedPurchaseOrder } from '@/types/purchaseOrder'
import type { MaterialCatalog, MaterialCatalogOptions, MaterialCatalogSummary, VersionedMaterialCatalog } from '@/types/materialCatalog'

const basePath = '/api/v1/purchase-groups/'
const packagingPath = '/api/v1/packaging-purchase-groups/'
const groupPath = (packaging?: boolean) => packaging ? packagingPath : basePath

function versionedGroup(response: AxiosResponse<DataResponse<PurchaseGroup>>): VersionedPurchaseGroup {
  return {
    data: response.data.data,
    etag: typeof response.headers?.etag === 'string' ? response.headers.etag : '',
  }
}

export async function fetchPurchaseGroups(query: PurchaseGroupQuery = {}, packaging?: boolean): Promise<PaginatedPurchaseGroups> {
  const { data } = await apiClient.get<PaginatedPurchaseGroups>(groupPath(packaging), { params: query })
  return data
}

export async function fetchPurchaseGroupFilterOptions(packaging?: boolean): Promise<PurchaseGroupFilterOptions> {
  const { data } = await apiClient.get<DataResponse<PurchaseGroupFilterOptions>>(`${groupPath(packaging)}filter-options/`)
  return data.data
}

export async function fetchVersionedPurchaseGroup(id: string, batchSessionId?: string, packaging?: boolean): Promise<VersionedPurchaseGroup> {
  return versionedGroup(await apiClient.get<DataResponse<PurchaseGroup>>(`${groupPath(packaging)}${id}/`,
    batchSessionId ? { params: { batch_session_id: batchSessionId } } : undefined,
  ))
}

export async function createPurchaseGroup(payload: PurchaseGroupInput): Promise<VersionedPurchaseGroup> {
  return versionedGroup(await apiClient.post<DataResponse<PurchaseGroup>>(basePath, payload, { timeout: 60000 }))
}

export async function deletePurchaseGroup(id: string, etag: string, packaging?: boolean): Promise<void> {
  if (!etag) throw new Error('采购需求版本信息缺失，请刷新后重试。')
  await apiClient.delete(`${groupPath(packaging)}${id}/`, { headers: { 'If-Match': etag } })
}

export async function completePurchaseGroup(id: string, remark: string, etag: string, packaging?: boolean): Promise<VersionedPurchaseGroup> {
  return versionedGroup(await apiClient.post<DataResponse<PurchaseGroup>>(
    `${groupPath(packaging)}${id}/complete/`,
    { remark },
    { headers: { 'If-Match': etag } },
  ))
}

export async function createPurchaseBatch(
  groupId: string,
  payload: PurchaseBatchInput,
  groupEtag: string,
): Promise<VersionedPurchaseOrder> {
  const response = await apiClient.post<DataResponse<PurchaseOrderDetail>>(
    `${basePath}${groupId}/batches/`,
    payload,
    { headers: groupEtag ? { 'If-Match': groupEtag } : {}, timeout: 30000 },
  )
  return {
    data: response.data.data,
    etag: typeof response.headers?.etag === 'string' ? response.headers.etag : '',
  }
}

export async function submitPurchaseSupplierBatch(
  groupId: string,
  payload: PurchaseBatchInput,
  groupEtag: string,
): Promise<PurchaseSupplierBatchResult> {
  const response = await apiClient.post<DataResponse<PurchaseSupplierBatchResult['data']>>(
    `${basePath}${groupId}/submit-supplier-batch/`,
    payload,
    { headers: { 'If-Match': groupEtag }, timeout: 30000 },
  )
  return {
    data: response.data.data,
    etag: typeof response.headers?.etag === 'string' ? response.headers.etag : '',
  }
}

export async function confirmPurchaseBatchPage(
  groupId: string,
  payload: PurchaseBatchPageConfirmationInput,
  groupEtag: string,
): Promise<VersionedPurchaseGroup> {
  return versionedGroup(await apiClient.post<DataResponse<PurchaseGroup>>(
    `${basePath}${groupId}/confirm-batch-page/`, payload, { headers: { 'If-Match': groupEtag }, timeout: 30000 },
  ))
}

export async function fetchPackagingPurchaseSourcePage(): Promise<PackagingPurchaseSourcesPage> {
  return (await apiClient.get<PackagingPurchaseSourcesPage>(`${packagingPath}sources/`)).data
}

export async function fetchPackagingPurchaseSources(): Promise<PackagingPurchaseSource[]> {
  return (await fetchPackagingPurchaseSourcePage()).data
}

export async function fetchPackagingPurchaseOptions(): Promise<PackagingPurchaseOptions> {
  const { data } = await apiClient.get<DataResponse<PackagingPurchaseOptions>>(`${packagingPath}options/`)
  return data.data
}

export async function fetchPackagingMaterials(): Promise<MaterialCatalogSummary[]> {
  return (await apiClient.get<DataResponse<MaterialCatalogSummary[]>>(`${packagingPath}materials/`)).data.data
}

export async function fetchPackagingMaterialOptions(): Promise<MaterialCatalogOptions> {
  return (await apiClient.get<DataResponse<MaterialCatalogOptions>>(`${packagingPath}material-options/`)).data.data
}

export async function fetchPackagingMaterial(id: string): Promise<VersionedMaterialCatalog> {
  const response = await apiClient.get<DataResponse<MaterialCatalog>>(`${packagingPath}materials/${encodeURIComponent(id)}/`)
  return { data: response.data.data, etag: typeof response.headers.etag === 'string' ? response.headers.etag : '' }
}

export async function addPackagingMaterialOption(id: string, fieldKey: string, value: string, etag: string): Promise<VersionedMaterialCatalog> {
  const response = await apiClient.post<DataResponse<MaterialCatalog>>(`${packagingPath}materials/${encodeURIComponent(id)}/options/`,
    { field_key: fieldKey, value }, { headers: { 'If-Match': etag } })
  return { data: response.data.data, etag: String(response.headers.etag || '') }
}

export async function writePackagingRequirement(groupIds: string[], sessionId: string, etag: string, requirement: PackagingRequirementInput) {
  return versionedPackagingPage(await apiClient.post<DataResponse<PurchaseGroup[]>>(
    `${packagingPath}requirements/`, { group_ids: groupIds, batch_session_id: sessionId, ...requirement },
    { headers: { 'If-Match': etag }, timeout: 30000 },
  ))
}

export async function preparePackagingPurchase(sources: PackagingPurchaseSource[]): Promise<PurchaseGroup[]> {
  const { data } = await apiClient.post<DataResponse<PurchaseGroup[]>>(`${packagingPath}prepare/`, {
    sources: packagingSourceRows(sources),
  })
  return data.data
}

function packagingSourceRows(sources: PackagingPurchaseSource[]) {
  return sources.map(({ production_task_id, bom_id, source_revision }) => ({ production_task_id, bom_id, source_revision }))
}

function versionedPackagingPage(response: AxiosResponse<DataResponse<PurchaseGroup[]>>) {
  return {
    groups: response.data.data,
    etag: typeof response.headers?.etag === 'string' ? response.headers.etag : '',
  }
}

export async function preparePackagingPurchasePage(sources: PackagingPurchaseSource[], groupIds: string[], sessionId: string) {
  return versionedPackagingPage(await apiClient.post<DataResponse<PurchaseGroup[]>>(`${packagingPath}prepare/`, {
    sources: packagingSourceRows(sources), group_ids: groupIds, batch_session_id: sessionId,
  }))
}

export async function fetchPackagingPurchasePage(groupIds: string[], sessionId: string) {
  const params = new URLSearchParams({ batch_session_id: sessionId })
  for (const id of groupIds) params.append('group_ids', id)
  return versionedPackagingPage(await apiClient.get<DataResponse<PurchaseGroup[]>>(`${packagingPath}batch-page/`, { params }))
}

export async function writePackagingPurchasePage(action: 'save' | 'confirm', groupIds: string[], sessionId: string, etag: string, batch?: PurchaseBatchInput, printFiles?: ReadonlyMap<string, File[]>, publishSheets = true) {
  const payload = { group_ids: groupIds, batch_session_id: sessionId, ...(batch ? { batch } : {}),
    ...(action === 'confirm' ? { publish_sheets: publishSheets } : {}) }
  let body: typeof payload | FormData = payload
  for (const row of batch?.lines ?? []) {
    for (const file of printFiles?.get(row.purchase_group_line_id) ?? []) {
      if (!(body instanceof FormData)) {
        body = new FormData()
        body.append('payload', JSON.stringify(payload))
      }
      body.append('print_' + row.purchase_group_line_id, file)
    }
  }
  return versionedPackagingPage(await apiClient.post<DataResponse<PurchaseGroup[]>>(
    `${packagingPath}${action}-page/`,
    body,
    { headers: { 'If-Match': etag }, timeout: 30000 },
  ))
}
