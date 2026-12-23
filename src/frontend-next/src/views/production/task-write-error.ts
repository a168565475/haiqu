import { isAxiosError } from 'axios';

interface WriteErrorPayload {
  detail?: string;
  error?: { message?: string; field_errors?: Record<string, string[]> };
}

/** 建单时的报错：后端指出具体字段的，先显示字段原因 */
export function taskWriteError(error: unknown): string {
  const data = isAxiosError(error) ? (error.response?.data as WriteErrorPayload | undefined) : undefined;
  const fieldError = Object.values(data?.error?.field_errors || {}).flat()[0];
  const reason = fieldError || data?.error?.message || data?.detail;
  return reason || (error instanceof Error ? error.message : '操作失败，请稍后重试。');
}
