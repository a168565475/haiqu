import { isAxiosError } from 'axios';
import { compactDecimal } from '@/utils/compactDecimal';

const isNumeric = (value: unknown) =>
  value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value));

const localeNumber = (value: unknown, maximumFractionDigits: number) =>
  isNumeric(value) ? Number(value).toLocaleString('zh-CN', { maximumFractionDigits }) : '—';

export const numberText = (value: unknown) => localeNumber(value, 2);

/** 附带料按四位小数保存，不能按两位显示 */
export const materialQuantity = (value: unknown) => localeNumber(value, 4);

export const metersText = (value: unknown) => (isNumeric(value) ? compactDecimal(Number(value).toFixed(2)) : '—');

export function dateText(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const month = String(date.getMonth() + 1).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${String(date.getDate()).padStart(2, '0')}`;
}

export function errorText(cause: unknown, fallback: string): string {
  if (isAxiosError(cause)) {
    const body = cause.response?.data as { error?: { message?: string }; detail?: string } | undefined;
    return body?.error?.message || (typeof body?.detail === 'string' ? body.detail : fallback);
  }
  return cause instanceof Error ? cause.message : fallback;
}

export const responseStatus = (cause: unknown) => (isAxiosError(cause) ? cause.response?.status : undefined);
