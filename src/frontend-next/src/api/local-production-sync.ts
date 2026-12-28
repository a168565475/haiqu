import type { ApiDataResponse } from '@/types/customer';
import { apiClient } from './request';

export interface LocalSyncState {
  id?: string;
  state: 'idle' | 'running' | 'done' | 'failed';
  step?: string;
  message?: string;
  result?: { tasks: number; boms: number; rows: number; files: number; seconds: number };
}

const path = '/api/v1/local-production-sync/';

/** 本机才有的接口；别处返回 404 */
export async function fetchLocalSync(): Promise<LocalSyncState> {
  const { data } = await apiClient.get<ApiDataResponse<LocalSyncState>>(path);
  return data.data;
}

/** 已经有一次在跑时不会再开一次，直接返回正在跑的那次 */
export async function startLocalSync(): Promise<LocalSyncState> {
  const { data } = await apiClient.post<ApiDataResponse<LocalSyncState>>(path, undefined, {
    validateStatus: status => status === 202 || status === 409
  });
  return data.data;
}
