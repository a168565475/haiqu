import type { InquiryItem } from '@/types/inquiry';
import type { ProductionTaskDetailInput } from '@/types/productionTask';
import type { SalesOrderBatchLine } from '@/types/salesOrder';

/** 从销售订单交付批次带出的一行 */
export interface ColorProductionLine {
  key: string;
  sourceLineId: string;
  productColorId: string;
  quantity: number;
  specialRequirements: string;
  packagingMethod: string;
}

/** 手动录入或文件导入的一行 */
export interface ManualProduct {
  key: string;
  item: InquiryItem;
  file: File | null;
  preview: string;
  packagingMethod: string;
  details: ProductionTaskDetailInput[];
}

export type Requirement = 'packaging' | 'production';

/** 两种来源统一成一种写法，供填要求和提交前核对使用 */
export interface ProductSummary {
  key: string;
  name: string;
  description: string;
  quantity: string;
  amount: string | null;
  packaging: string;
  production: string;
}

export const newPlan = () => ({
  plannedStartDate: '',
  plannedEndDate: '',
  productionPriority: 'NORMAL' as 'URGENT' | 'HIGH' | 'NORMAL' | 'LOW',
  productionBatchNumber: '',
  followerIds: [] as string[],
  deliveryDate: '',
  salespersonId: '',
  orderDate: '',
  preproductionSample: false,
  includesTax: false,
  taxRate: null as 3 | 5 | 7 | null,
  tolerance: '0',
  isRepeat: false,
  deliveryMethod: 'SINGLE' as 'SINGLE' | 'SPLIT'
});
export type Plan = ReturnType<typeof newPlan>;

export const formatQuantity = (value: string | number) =>
  Number(value || 0).toLocaleString('zh-CN', { maximumFractionDigits: 4 });

export function money(value: string | number | null | undefined) {
  if (value === undefined || value === null || value === '') return '—';
  return Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

/** 默认本次数量：未分配的原数量和剩余额度取小值，向下取整 */
export function draftQuantity(line: SalesOrderBatchLine) {
  const nominalRemaining = Math.max(Number(line.quantity) - Number(line.allocated_quantity || 0), 0);
  return Math.max(0, Math.floor(Math.min(nominalRemaining, Number(line.remaining_quantity || nominalRemaining))));
}

/** 不同单位分开合计，不能直接相加 */
export function sumByUnit(rows: Array<{ unit: string; amount: number }>) {
  const totals = new Map<string, number>();
  rows.forEach(({ unit, amount }) => totals.set(unit, (totals.get(unit) || 0) + amount));
  return [...totals].map(([unit, amount]) => `${formatQuantity(amount)} ${unit}`).join(' / ') || '—';
}

export const joinText = (...parts: Array<string | null | undefined>) => parts.filter(Boolean).join('，');

export function revokePreview(row?: ManualProduct) {
  if (row?.preview.startsWith('blob:')) URL.revokeObjectURL(row.preview);
}
