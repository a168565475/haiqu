import type { StatusTone } from '@/components/list/status-tone';
import type { Bom } from '@/types/bom';

const sectionLabels: Record<string, string> = { PROFILE: '型材', ACCESSORY: '配件', FABRIC: '面辅料' };

/** 型材 2 · 配件 5：配件下有多个分区，按大类合计 */
export function sectionText({ section_summary: summary }: Bom) {
  const counts = new Map<string, number>();
  summary.forEach(item => {
    const label = sectionLabels[item.type] || item.label;
    counts.set(label, (counts.get(label) ?? 0) + item.count);
  });
  return [...counts].map(([label, count]) => `${label} ${count}`).join(' · ') || '尚未添加用料明细';
}

/** 订单变更和数量待确认都要人处理，优先于 BOM 自身状态显示 */
export function bomStatus(row: Bom): { label: string; tone: StatusTone } {
  if (row.is_order_product_outdated) return { label: '订单产品已变更', tone: 'waiting' };
  if (row.is_order_quantity_outdated) return { label: '订单数量已变更', tone: 'waiting' };
  if (row.quantity_requires_confirmation) return { label: '数量待确认', tone: 'waiting' };
  return { label: row.status_display, tone: row.status === 'VERIFIED' ? 'active' : 'waiting' };
}
