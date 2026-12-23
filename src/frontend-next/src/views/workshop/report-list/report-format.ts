import { apiErrorMessage } from '@/utils/api-error';
import type { WorkReportLine, WorkReportProductOption } from '@/types/workshopReporting';

export const recordsError = (error: unknown, fallback = '报工记录加载失败，请重试。') =>
  apiErrorMessage(error, { fallback });

/** 报工数量最多保留四位小数 */
export function quantityText(value: string | number | null | undefined) {
  if (value === null || value === undefined || value === '') return '—';
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString('zh-CN', { maximumFractionDigits: 4 }) : '—';
}

export function progressPercent(line: WorkReportLine) {
  const required = Number(line.required_quantity);
  const reported = Number(line.cumulative_quantity);
  if (!Number.isFinite(required) || required <= 0 || !Number.isFinite(reported)) return 0;
  return Math.min(100, Math.max(0, Math.round((reported / required) * 100)));
}

export function productLabel(product: WorkReportProductOption) {
  const code = product.code || (product.number ? `编号 ${product.number}` : '无编码');
  return `${code} · ${product.name} · ${product.task_number}`;
}

/** 已选项始终留在选项里，换关键词搜索后不会显示成编号 */
export function withSelected<T extends { id: string }>(matches: T[], selected: T[]) {
  return [...new Map([...selected, ...matches].map(item => [item.id, item])).values()];
}
