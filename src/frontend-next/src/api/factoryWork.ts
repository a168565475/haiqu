import { apiClient } from './request'
import type { FactoryWork, FactoryWorkAction } from '@/types/factoryWork'

const root = '/api/v1/factory-work/'
const workUrl = (id: string) => `${root}${encodeURIComponent(id)}/`

export async function fetchFactoryWorkList() {
  const response = await apiClient.get<{ items: FactoryWork[] }>(root)
  return response.data.items
}

export async function fetchFactoryWork(id: string) {
  const response = await apiClient.get<FactoryWork>(workUrl(id))
  return { data: response.data, etag: response.headers.etag || '' }
}

export async function postFactoryFeedback(id: string, action: FactoryWorkAction, note: string, etag: string, key: string) {
  const response = await apiClient.post<FactoryWork>(`${workUrl(id)}feedback/`, { action, note }, {
    headers: { 'If-Match': etag, 'Idempotency-Key': key },
  })
  return { data: response.data, etag: response.headers.etag || '' }
}
