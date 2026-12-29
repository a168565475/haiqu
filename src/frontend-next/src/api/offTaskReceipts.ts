import type { OffTaskOptions, OffTaskPayload } from '@/types/offTaskReceipts';
import { apiClient } from './request';

const root = '/api/v1/off-task-finished-receipts/';

export async function fetchOffTaskOptions() {
  const { data } = await apiClient.get<{ data: OffTaskOptions }>(`${root}options/`, { timeout: 15000 });
  return data.data;
}

export async function submitOffTaskReceipts(payload: OffTaskPayload) {
  const { data } = await apiClient.post<{ data: { items: { id: string; receipt_number: string }[] } }>(root, payload, {
    timeout: 30000
  });
  return data.data.items;
}

export async function deleteOffTaskReceipt(id: string, etag: string): Promise<void> {
  await apiClient.delete(`${root}${encodeURIComponent(id)}/`, { headers: { 'If-Match': etag }, timeout: 30000 });
}
