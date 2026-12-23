import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';

/** 后端逐项校验的说明最具体，优先显示 */
export function receivingErrorMessage(error: unknown, fallback: string): string {
  if (isAxiosError(error)) {
    const fields: Record<string, string[]> = error.response?.data?.error?.field_errors ?? {};
    const [detail] = Object.values(fields).flat();
    if (detail) return detail;
  }
  return apiErrorMessage(error, { fallback });
}

/** 超时、断网或网关错误：后端可能已经收下，不能当成失败 */
export function receiptResponseUncertain(error: unknown): boolean {
  if (!isAxiosError(error)) return false;
  const lost = ['ECONNABORTED', 'ETIMEDOUT', 'ERR_NETWORK'].includes(error.code || '');
  return lost || error.response?.status === 502 || error.response?.status === 504;
}
