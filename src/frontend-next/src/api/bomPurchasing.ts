import type { BomPurchaseFlag, BomPurchaseResult } from '@/types/bomPurchasing';
import type { DataResponse } from '@/types/referenceData';
import { apiClient } from './request';

/** 采购标了“有问题”的行，按 BOM 编号列出；没有的不返回 */
export async function fetchBomPurchaseFlags(ids: string[]): Promise<Record<string, BomPurchaseFlag[]>> {
  if (!ids.length) return {};
  const { data } = await apiClient.get<DataResponse<Record<string, BomPurchaseFlag[]>>>(
    '/api/v1/boms/purchase-flags/',
    { params: { ids: ids.join(',') } }
  );
  return data.data;
}

/** 这张 BOM 里采购多下、少下、不买、标了有问题的行 */
export async function fetchBomPurchaseResults(bomId: string): Promise<BomPurchaseResult[]> {
  const { data } = await apiClient.get<DataResponse<BomPurchaseResult[]>>(
    `/api/v1/boms/${encodeURIComponent(bomId)}/purchase-results/`
  );
  return data.data;
}
