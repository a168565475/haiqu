import type { StatusTone } from '@/components/list/status-tone';
import type { PurchaseReturn, ReturnOrderStatus } from '@/types/purchaseReturn';

/** 筛选里的说法是「下一步要做什么」，列表里的说法是「已经到哪一步」 */
export const statuses: Array<{ value: ReturnOrderStatus; label: string }> = [
  { value: 'QUALITY_GENERATED', label: '待确认退货' },
  { value: 'PROCUREMENT_CONFIRMED', label: '待退货完成' },
  { value: 'COMPLETED', label: '退货完成' }
];

const statusTags: Record<ReturnOrderStatus, { label: string; tone: StatusTone }> = {
  QUALITY_GENERATED: { label: '品质生成', tone: 'waiting' },
  PROCUREMENT_CONFIRMED: { label: '已确认退货', tone: 'active' },
  COMPLETED: { label: '退货完成', tone: 'done' }
};

export function statusTag(row: PurchaseReturn): { label: string; tone: StatusTone } {
  return statusTags[row.status] ?? { label: '未知状态', tone: 'neutral' };
}

/** 还能继续推进的状态 */
export function isPending(row: PurchaseReturn): boolean {
  return row.status === 'QUALITY_GENERATED' || row.status === 'PROCUREMENT_CONFIRMED';
}

/** 退货单冻结了材料属性时只认冻结值，旧单才读行上的字段 */
export function materialField(row: PurchaseReturn, field: 'color' | 'material'): string {
  const values = row.lines.map(line => {
    if (line.material_selection_snapshot?.schema_version === 1) {
      return line.material_selection_snapshot.attributes[field] || '—';
    }
    return line[field]?.trim() || '—';
  });
  return values.join('、') || '—';
}
