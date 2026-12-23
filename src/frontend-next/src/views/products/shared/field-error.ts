import { apiErrorMessage } from '@/utils/api-error';

interface FieldErrorResponse {
  response?: { status?: number; data?: { error?: { field_errors?: Record<string, string[]> } } };
}

/** 保存资料时后端会指出哪一项填错，优先显示那一句 */
export function fieldErrorMessage(error: unknown, fallback: string): string {
  const fields = (error as FieldErrorResponse | null)?.response?.data?.error?.field_errors ?? {};
  return Object.values(fields).flat()[0] || apiErrorMessage(error, { fallback });
}

export const responseStatus = (error: unknown) => (error as FieldErrorResponse | null)?.response?.status;
