import type { ProductionBoardPayload, WarehouseBoardPayload } from '@/types/boards';
import { apiClient } from './request';

export async function fetchProductionBoard(signal?: AbortSignal): Promise<ProductionBoardPayload> {
  const response = await apiClient.get<{ data: ProductionBoardPayload }>('/api/v1/production-board/', { signal });
  return response.data.data;
}

export async function fetchWarehouseBoard(signal?: AbortSignal): Promise<WarehouseBoardPayload> {
  const response = await apiClient.get<{ data: WarehouseBoardPayload }>('/api/v1/warehouse-board/', { signal });
  return response.data.data;
}
