import { apiClient } from './request'
import type { PaginatedProductionData, ProductionDataQuery, ProductionDataRecord, ProductionDataResource } from '@/types/productionData'

const basePath = '/api/v1/reference-data/'

async function fetchProductionDataList<T extends ProductionDataRecord>(
  resource: ProductionDataResource,
  query: ProductionDataQuery = {},
): Promise<PaginatedProductionData<T>> {
  const { data } = await apiClient.get<PaginatedProductionData<T>>(`${basePath}${resource}/`, { params: query })
  return data
}

export async function fetchAllProductionDataRecords<T extends ProductionDataRecord>(
  resource: ProductionDataResource,
): Promise<T[]> {
  const firstPage = await fetchProductionDataList<T>(resource, {
    page: 1,
    page_size: 100,
    status: 'ACTIVE',
  })
  if (firstPage.meta.total_pages <= 1) return firstPage.data
  const remainingPages = await Promise.all(
    Array.from({ length: firstPage.meta.total_pages - 1 }, (_, index) => (
      fetchProductionDataList<T>(resource, {
        page: index + 2,
        page_size: 100,
        status: 'ACTIVE',
      })
    )),
  )
  return [firstPage.data, ...remainingPages.map((page) => page.data)].flat()
}
