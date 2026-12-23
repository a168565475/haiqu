import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';

/** 领料会扣库存，超时后结果不明，必须提示先核对单据而不是直接重试 */
export function requestMessage(error: unknown, timeoutText: string): string {
  const timedOut = isAxiosError(error) && !error.response && ['ECONNABORTED', 'ETIMEDOUT'].includes(error.code ?? '');
  return timedOut ? timeoutText : apiErrorMessage(error, { fallback: '操作失败，请稍后重试。' });
}
