import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';
import type { SupplierPurchaseSheet } from '@/types/purchaseOrder';

interface FieldErrorPayload {
  error?: { field_errors?: Record<string, string[]> };
}

export const isVersionConflict = (error: unknown) => isAxiosError(error) && error.response?.status === 412;

export function sheetErrorMessage(error: unknown, fallback: string): string {
  if (isVersionConflict(error)) return '采购表已被其他人修改，请刷新后再编辑。';
  const fieldErrors = isAxiosError<FieldErrorPayload>(error) ? error.response?.data?.error?.field_errors : undefined;
  return Object.values(fieldErrors ?? {}).flat()[0] || apiErrorMessage(error, { fallback });
}

/** 采购记录金额：四位小数按分四舍五入，按文本计算不丢精度；按实重结算的合同没有金额 */
export function money(value: number | string | null): string {
  if (value === null) return '待结算';
  const raw = typeof value === 'number' ? value.toFixed(4) : String(value ?? '').trim();
  const parts = /^(\d+)(?:\.(\d{1,4}))?$/.exec(raw);
  if (!parts) return '¥—';
  const cents = (BigInt(parts[1]) * 10000n + BigInt((parts[2] || '').padEnd(4, '0')) + 50n) / 100n;
  return `¥${cents / 100n}.${String(cents % 100n).padStart(2, '0')}`;
}

const autoSealTemplates = ['FABRIC', 'FOAM_CUTTING', 'AUXILIARY', 'PLASTIC_PART', 'WEBBING_ACTUAL_WEIGHT'];

/** 这些模板的原版 Excel 自带甲方印章，不需要上传；打样采购除外 */
export function hasAutoSeal(sheet: SupplierPurchaseSheet): boolean {
  return sheet.content_snapshot.order.source_type !== 'SAMPLE' && autoSealTemplates.includes(sheet.template_code || '');
}
