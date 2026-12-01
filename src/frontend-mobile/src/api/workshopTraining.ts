import { apiClient } from '@/utils/request'

export async function workshopTrainingAvailable(signal: AbortSignal) {
  const { data } = await apiClient.get<{ available: boolean }>('/api/workshop-training/', {
    params: { availability: 1 }, signal,
  })
  return data.available === true
}
