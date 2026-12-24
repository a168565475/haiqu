import { apiClient } from './request'
import type { DataResponse } from '@/types/referenceData'
import type { MenuTodos } from '@/types/menuTodos'

export async function fetchMenuTodos(signal?: AbortSignal): Promise<MenuTodos> {
  return (await apiClient.get<DataResponse<MenuTodos>>('/api/v1/menu-todos/', { signal, timeout: 15000 })).data.data
}
