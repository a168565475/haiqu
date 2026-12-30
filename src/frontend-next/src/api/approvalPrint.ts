import type { ApprovalPage, ApprovalSlip } from '@/types/approvalPrint';
import { apiClient } from './request';

const root = '/api/v1/wecom/approvals/';

/** 读完这段日期的所有页。一页里可能全是请假之类，不能按空页判断读完 */
export async function fetchApprovals(start: string, end: string, signal: AbortSignal): Promise<ApprovalSlip[]> {
  const slips = new Map<string, ApprovalSlip>();
  let cursor = '';
  do {
    // 下一页的位置要等上一页返回
    // eslint-disable-next-line no-await-in-loop
    const { data: page } = await apiClient.get<ApprovalPage>(root, {
      params: { start, end, cursor },
      signal,
      timeout: 90000
    });
    page.data.forEach(row => slips.set(row.id, row));
    cursor = page.next_cursor;
  } while (cursor);
  return [...slips.values()].sort((a, b) => b.submitted_at - a.submitted_at);
}

export async function printApprovals(numbers: string[]): Promise<Blob> {
  return (await apiClient.post<Blob>(`${root}print/`, { numbers }, { responseType: 'blob', timeout: 120000 })).data;
}
