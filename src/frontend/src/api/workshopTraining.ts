import { apiClient } from './request'
import type { DirectorWorkshop } from '@/types/workshopDirectorWorkbench'

export interface TrainingPreview { workshop: DirectorWorkshop; device: 'desktop' | 'mobile' }

export async function workshopTrainingAvailable(signal: AbortSignal, workshop?: DirectorWorkshop) {
  const { data } = await apiClient.get<{ available: boolean }>('/api/workshop-training/', {
    params: { availability: 1, workshop }, signal,
  })
  return data.available === true
}

export async function fetchTrainingManagement(signal: AbortSignal) {
  const url = '/api/workshop-training/manage/'
  const response = await apiClient.get<string>(url, {
    signal, responseType: 'text', headers: { Accept: 'text/html' },
  })
  const expectedUrl = new URL(apiClient.getUri({ url }), window.location.href).href
  if (response.request?.responseURL !== expectedUrl || !/^text\/html(?:\s*;|$)/i.test(String(response.headers['content-type'])) || typeof response.data !== 'string') {
    throw new Error('未收到车间练习数据管理页面。')
  }
  return response.data
}

export async function launchTrainingPreview(preview: TrainingPreview, signal: AbortSignal) {
  const response = await apiClient.get<{ url: string }>('/api/workshop-training/preview/', {
    params: { ...preview, native: 1 }, timeout: 180000, signal, headers: { Accept: 'application/json' },
  })
  if (typeof response.data?.url !== 'string') throw new Error('未收到练习站点地址。')
  const target = new URL(response.data.url, window.location.href)
  if (!['https:', 'http:'].includes(target.protocol)) throw new Error('练习站点地址无效。')
  return target.href
}
