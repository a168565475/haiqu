import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';

interface FieldErrorPayload {
  error?: { field_errors?: Record<string, string[] | string> };
}

/** 先说具体字段的问题，再说版本过期，其余用全站统一提示 */
export function orderErrorMessage(error: unknown, fallback: string): string {
  const response = isAxiosError<FieldErrorPayload>(error) ? error.response : undefined;
  const fieldError = Object.values(response?.data?.error?.field_errors ?? {})
    .flat()
    .find(Boolean);
  if (fieldError) return String(fieldError);
  if (response?.status === 412) return '订单已被其他人修改，请刷新后再操作。';
  if (response?.status === 428) return '页面版本信息已失效，请刷新后再操作。';
  return apiErrorMessage(error, { fallback });
}
