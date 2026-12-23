import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';

export const httpStatus = (error: unknown) => (isAxiosError(error) ? error.response?.status : undefined);

export const isForbidden = (error: unknown) => [401, 403].includes(httpStatus(error) ?? 0);

/** 提交已发出但拿不到明确结果：断网、超时或服务异常 */
export function isUncertain(error: unknown) {
  const status = httpStatus(error);
  return !status || status >= 500;
}

interface ServerError {
  code?: string;
  message?: string;
  field_errors?: Record<string, unknown>;
  details?: unknown;
  meta?: Record<string, unknown>;
}

export const serverError = (error: unknown): ServerError | undefined =>
  isAxiosError(error) ? error.response?.data?.error : undefined;

/** 财务接口写明了原因时一律原样显示，包括登录失效和无权 */
const serverMessage = (error: unknown) => serverError(error)?.message;

export function requestMessage(error: unknown, fallback = '请求未完成，请检查网络后重试。') {
  if (isAxiosError(error)) return serverMessage(error) || apiErrorMessage(error, { fallback });
  return error instanceof Error ? error.message : fallback;
}

export function serverFieldErrors(error: unknown): Record<string, unknown> {
  return serverError(error)?.field_errors ?? {};
}

/** 字段错误：同一字段有多条时合成一句 */
export function readFieldErrors(error: unknown): Record<string, string> {
  return Object.fromEntries(
    Object.entries(serverFieldErrors(error)).map(([key, value]) => [
      key,
      Array.isArray(value) ? value.join('；') : String(value)
    ])
  );
}

/** 选项、明细一类读取失败：有服务端说明就显示，否则用固定提示，不把技术性原因给填单的人看 */
export const loadMessage = (error: unknown, fallback: string) => serverMessage(error) || fallback;
