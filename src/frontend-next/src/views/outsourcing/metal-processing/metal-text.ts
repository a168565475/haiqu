import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';

/** 页面自己抛出的校验说明直接显示，接口错误按统一规则转换 */
export function errorText(cause: unknown, fallback: string): string {
  if (!isAxiosError(cause) && cause instanceof Error) return cause.message;
  return apiErrorMessage(cause, { fallback });
}

export function today(): string {
  const date = new Date();
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** 不是范围内的正整数时返回 0 */
export function positiveInteger(value: string, maximum: number): number {
  if (!/^\d+$/.test(value.trim())) return 0;
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed > 0 && parsed <= maximum ? parsed : 0;
}

export function blockerTexts(blockers: string[] | Record<string, string | string[]> | undefined): string[] {
  return Object.values(blockers || {}).flat();
}
