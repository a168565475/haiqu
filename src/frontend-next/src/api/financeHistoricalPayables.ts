import type { HistoricalPayableList } from '@/types/financeHistoricalPayables'
import { apiClient } from './request'

export async function listHistoricalPayables(page: number, q: string, signal: AbortSignal, factoriesOnly = false) {
  const endpoint = '/api/v1/finance/historical-payables/'
  const response = await apiClient.get<HistoricalPayableList>(factoriesOnly ? endpoint + 'factories/' : endpoint, {
    params: { page, page_size: 50, q }, signal,
  })
  return response.data
}
