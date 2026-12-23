import { formatQuantity } from '@/utils/format';
import type { StatusTone } from '@/components/list/status-tone';
import type { PurchaseGroup, PurchaseGroupProgress, PurchaseGroupStatus } from '@/types/purchaseGroup';
import { groupProductRows } from '../purchaseGroupDisplay';

const statusTags: Record<PurchaseGroupStatus, { label: string; tone: StatusTone }> = {
  PENDING: { label: '待采购', tone: 'neutral' },
  PURCHASING: { label: '采购中', tone: 'active' },
  COMPLETED: { label: '采购完成', tone: 'done' },
  UNKNOWN: { label: '来源待核对', tone: 'waiting' }
};

export const groupStatusTag = (group: PurchaseGroup) => statusTags[group.display_status ?? group.progress.status];

export function groupProducts(group: PurchaseGroup) {
  const sources = group.products?.length ? group.products : [group.product];
  return groupProductRows(group).map((product, index) => ({
    ...product,
    quantity: formatQuantity(sources[index]?.order_quantity, sources[index]?.order_unit)
  }));
}

/** 各材料进度的平均值；来源或数量对不上时返回 null，显示为待核对 */
export function totalPurchaseProgress(progress: PurchaseGroupProgress): number | null {
  const { lines, line_count: lineCount, status } = progress;
  if (status === 'UNKNOWN' || !lines.length || lines.length !== lineCount) return null;
  const percentages = lines.map(({ progress_percent: percent }) =>
    percent !== null && /^\d+(?:\.\d+)?$/.test(percent) ? Number(percent) : Number.NaN
  );
  if (percentages.some(value => !Number.isFinite(value))) return null;
  const satisfied = lines.filter(line => line.is_satisfied).length;
  if (satisfied !== progress.satisfied_line_count || (status === 'COMPLETED') !== (satisfied === lineCount))
    return null;
  if (satisfied === lineCount) return 100;
  const average = percentages.reduce((sum, value) => sum + Math.min(value, 100), 0) / lineCount;
  // 逐项百分比已四舍五入，只有原始数量全部达标才显示 100%
  return Math.min(Math.round(average * 10) / 10, 99.9);
}
