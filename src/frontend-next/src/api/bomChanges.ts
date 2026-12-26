import { AxiosError } from 'axios';
import type { BomChange, BomChangeRecord } from '@/types/bomChange';
import type { DataResponse } from '@/types/referenceData';
import { apiClient } from './request';

/** 这款产品的 BOM 确认后又改过几次，新的在前 */
export async function fetchBomChanges(bomId: string): Promise<BomChangeRecord[]> {
  const { data } = await apiClient.get<DataResponse<BomChangeRecord[]>>(
    `/api/v1/boms/${encodeURIComponent(bomId)}/changes/`
  );
  return data.data;
}

export interface ChangeReasonNeeded {
  changes: BomChange[];
  suggested_reason: string;
}

/** 后端因为“确认过又改了，没写原因”没有确认；带回改了什么 */
export function changeReasonNeeded(error: unknown): ChangeReasonNeeded | null {
  if (!(error instanceof AxiosError)) return null;
  const detail = (error.response?.data as { error?: { code?: string; meta?: ChangeReasonNeeded } } | undefined)?.error;
  return detail?.code === 'BOM_CHANGE_REASON_REQUIRED' && detail.meta ? detail.meta : null;
}
