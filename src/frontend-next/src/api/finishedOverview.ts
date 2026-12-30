import type { AxiosResponse } from 'axios';
import type {
  FinishedGoodsOverview,
  LegacyFinishedOrder,
  LegacyFinishedOrderPatch,
  VersionedLegacyFinishedOrder
} from '@/types/finishedOverview';
import { apiClient } from './request';

type DataEnvelope<T> = { data: T };

function unwrap<T>(payload: DataEnvelope<T> | T): T {
  return payload && typeof payload === 'object' && 'data' in payload ? payload.data : (payload as T);
}

function versioned(
  response: AxiosResponse<DataEnvelope<LegacyFinishedOrder> | LegacyFinishedOrder>
): VersionedLegacyFinishedOrder {
  return {
    data: unwrap(response.data),
    etag: typeof response.headers.etag === 'string' ? response.headers.etag : ''
  };
}

export async function fetchFinishedOverview(signal?: AbortSignal): Promise<FinishedGoodsOverview> {
  const { data } = await apiClient.get<DataEnvelope<FinishedGoodsOverview>>('/api/v1/finished-goods-overview/', {
    signal
  });
  return data.data;
}

export async function fetchLegacyFinishedOrder(id: string): Promise<VersionedLegacyFinishedOrder> {
  const response = await apiClient.get<DataEnvelope<LegacyFinishedOrder> | LegacyFinishedOrder>(
    `/api/v1/legacy-finished-orders/${encodeURIComponent(id)}/`
  );
  return versioned(response);
}

export async function updateLegacyFinishedOrder(
  id: string,
  body: LegacyFinishedOrderPatch,
  etag: string
): Promise<VersionedLegacyFinishedOrder> {
  const response = await apiClient.patch<DataEnvelope<LegacyFinishedOrder> | LegacyFinishedOrder>(
    `/api/v1/legacy-finished-orders/${encodeURIComponent(id)}/`,
    body,
    { headers: { 'If-Match': etag } }
  );
  return versioned(response);
}
