import { compactDecimal } from '@/utils/compactDecimal';
import { materialAttributeFields } from '@/utils/materialAttributes';
import type { StatusTone } from '@/components/list/status-tone';
import type { PurchaseBatchSummary, PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import type { PurchaseOrderStatus } from '@/types/purchaseOrder';
import { isHardwareWeightLine } from '../purchaseWeight';

const batchStatusTags: Partial<Record<PurchaseOrderStatus, { label: string; tone: StatusTone }>> = {
  DRAFT: { label: '草稿', tone: 'neutral' },
  SUBMITTED: { label: '已确认', tone: 'waiting' },
  PURCHASING: { label: '采购中', tone: 'active' },
  COMPLETED: { label: '采购完成', tone: 'done' }
};

export function batchStatusTag(batch: PurchaseBatchSummary) {
  return batchStatusTags[batch.display_status ?? batch.status] ?? { label: '来源待核对', tone: 'neutral' as const };
}

/** 按重量采购的管材 */
function isWeightPipeLine({ source_snapshot: snapshot }: PurchaseGroupProgressLine): boolean {
  if (snapshot.section_type_snapshot !== 'PROFILE') return false;
  return (
    String(snapshot.source_unit_text || '').toUpperCase() === 'KG' || Boolean(snapshot.suggested_purchase_weight_kg)
  );
}

function isWeightLine(line: PurchaseGroupProgressLine): boolean {
  const { source_snapshot: snapshot } = line;
  return (
    isWeightPipeLine(line) ||
    isHardwareWeightLine({
      section_type_snapshot: snapshot.section_type_snapshot,
      section_title_snapshot: snapshot.section_title_snapshot,
      source_unit_text: line.source_unit_text || snapshot.source_unit_text,
      suggested_purchase_weight_kg: snapshot.suggested_purchase_weight_kg,
      calculation_snapshot: snapshot.calculation_snapshot
    })
  );
}

/** 按根收货的材料，正在采购和合格入库改用根数；采购量始终用采购单位 */
export function quantityText(
  line: PurchaseGroupProgressLine,
  quantity: string | null,
  receiptBars?: string | null
): string {
  if (line.receipt_quantity_mode === 'ROOTS' && receiptBars !== undefined) {
    return receiptBars === null ? '待核对' : `${receiptBars} 根`;
  }
  return `${compactDecimal(quantity)} ${isWeightLine(line) ? 'kg' : line.source_unit_text}`.trim();
}

export function remainingText(line: PurchaseGroupProgressLine): string {
  const { remaining_purchase_quantity: remaining } = line;
  return remaining === undefined ? '—' : `${compactDecimal(remaining, '待核对')} ${line.source_unit_text}`.trim();
}

export function progressText(line: PurchaseGroupProgressLine): string {
  return line.progress_percent === null ? '来源待核对' : `${compactDecimal(line.progress_percent)}%`;
}

/** 悬停属性：采购时冻结的材料属性，加上换算采购量用的单重或原长 */
export function lineAttributeFields(line: PurchaseGroupProgressLine) {
  const { source_snapshot: snapshot } = line;
  const fields = materialAttributeFields(snapshot).map(({ key, label, value }) => ({ key, label, value }));
  const measured = (value: unknown, unit: string) => (value ? `${compactDecimal(String(value))} ${unit}` : '待核对');
  if (isWeightPipeLine(line)) {
    fields.push({ key: 'bar_weight', label: '每根标准重量', value: measured(snapshot.raw_bar_weight_kg, 'kg/根') });
  } else if (snapshot.section_type_snapshot === 'PROFILE') {
    fields.push({ key: 'bar_length', label: '采购原长', value: measured(snapshot.raw_bar_length_m, '米/根') });
  } else if (isWeightLine(line) && snapshot.calculation_snapshot.hardware_unit_weight_kg) {
    const weight = snapshot.calculation_snapshot.hardware_unit_weight_kg;
    fields.push({ key: 'unit_weight', label: '单个材料重量', value: measured(weight, 'kg/个') });
  }
  return fields;
}
