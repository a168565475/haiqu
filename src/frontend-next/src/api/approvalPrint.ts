import type { ApprovalSlip } from '@/types/approvalPrint';
import { apiClient } from './request';

const root = '/api/v1/wecom/approvals/';

/** ERP 里存着的，不向企业微信读取 */
export async function fetchSavedApprovals(start: string, end: string, signal: AbortSignal): Promise<ApprovalSlip[]> {
  return (await apiClient.get<{ data: ApprovalSlip[] }>(root, { params: { start, end }, signal })).data.data;
}

/** 从企业微信补上新的、更新还没批完的，返回这段日期的全部。头一次要读的多，等得久一点 */
export async function syncApprovals(start: string, end: string, signal: AbortSignal): Promise<ApprovalSlip[]> {
  return (await apiClient.post<{ data: ApprovalSlip[] }>(root, { start, end }, { signal, timeout: 120000 })).data.data;
}

/** 带附件的头一次要从企业微信下载，慢一些 */
export async function printApprovals(numbers: string[], attachments: boolean): Promise<Blob> {
  const options = { responseType: 'blob', timeout: 120000 } as const;
  return (await apiClient.post<Blob>(`${root}print/`, { numbers, attachments }, options)).data;
}

export async function exportApprovals(start: string, end: string, numbers: string[]): Promise<Blob> {
  const options = { responseType: 'blob', timeout: 60000 } as const;
  return (await apiClient.post<Blob>(`${root}export/`, { start, end, numbers }, options)).data;
}
