import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';

export type BizPermission =
  | 'view_bizorder'
  | 'change_bizorder'
  | 'follow_bizorder'
  | 'pay_bizpayment'
  | 'view_bizsupplier'
  | 'change_bizsupplier'
  | 'view_bizsupplieraccount'
  | 'manage_bizsettings';

export function useBizAccess() {
  const auth = useAuthStore();
  return (code: BizPermission) => auth.user?.is_superuser === true || auth.hasPermission(`business_purchasing.${code}`);
}

/** 别人先改过这张单子 */
export const isStale = (error: unknown) => isAxiosError(error) && error.response?.status === 412;

export const isConflict = (error: unknown) => isAxiosError(error) && error.response?.status === 409;

/** 后端指出具体哪一项不对时，优先说那一项 */
export function bizError(error: unknown, fallback: string): string {
  const fields = isAxiosError(error)
    ? (error.response?.data as { error?: { field_errors?: Record<string, unknown> } } | undefined)?.error?.field_errors
    : undefined;
  const messages = Object.values(fields ?? {})
    .flat(5)
    .filter((item): item is string => typeof item === 'string');
  return messages.length ? messages.join(' ') : apiErrorMessage(error, { fallback });
}
