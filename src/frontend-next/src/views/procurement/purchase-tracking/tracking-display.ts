import { formatDateTime } from '@/utils/format';
import type { StatusTone } from '@/components/list/status-tone';
import type {
  PurchaseTrackingArrival,
  PurchaseTrackingCoverage,
  PurchaseTrackingRisk,
  PurchaseTrackingRiskCode,
  PurchaseTrackingRow
} from '@/types/purchaseTracking';

export type TrackingItem = PurchaseTrackingArrival | PurchaseTrackingCoverage;

export interface RiskTag {
  tone: StatusTone;
  /** 同一颜色里最急的几种加粗加深，例如只剩一天 */
  urgent: boolean;
  label: string;
}

const DEADLINE_CODES: PurchaseTrackingRiskCode[] = ['OVERDUE', 'DUE_TODAY', 'NEAR_DUE'];
const PURCHASE_NOW_CODES: PurchaseTrackingRiskCode[] = ['PURCHASE_OVERDUE', 'PURCHASE_DUE_TODAY'];
const MISSING_DATA_CODES: PurchaseTrackingRiskCode[] = [
  'BOM_CONFIRMATION_UNKNOWN',
  'SCHEDULE_DATE_UNKNOWN',
  'ORDER_DELIVERY_UNKNOWN',
  'PURCHASE_RULE_UNKNOWN'
];

export function riskText(row: PurchaseTrackingRow, risks = row.risks): string {
  const labels = risks.map(item => item.label);
  if (!row.source_reliable && !row.verification_notes.length) labels.push('来源待核对');
  labels.push(...row.verification_notes);
  return labels.length ? labels.join('、') : '—';
}

/** 最要紧的一条放最前面，其余提示照常保留 */
function primaryFirst(row: PurchaseTrackingRow, primary: PurchaseTrackingRisk | undefined) {
  return riskText(row, primary ? [primary, ...row.risks.filter(item => item !== primary)] : row.risks);
}

function levelTone(row: PurchaseTrackingRow): StatusTone {
  const levels = row.risks.map(item => item.level);
  if (levels.includes('danger')) return 'danger';
  if (levels.includes('warning')) return 'waiting';
  return levels.includes('success') ? 'done' : 'neutral';
}

export function isDanger(row: PurchaseTrackingRow): boolean {
  return row.risks.some(item => item.level === 'danger');
}

export function arrivalTag(row: PurchaseTrackingArrival): RiskTag {
  const codes = row.risks.map(item => item.code);
  // 退货风险可能排在临期风险前，交期状态优先露出倒计时
  const label = primaryFirst(
    row,
    row.risks.find(item => DEADLINE_CODES.includes(item.code))
  );
  if (codes.includes('OVERDUE') || codes.includes('DUE_TODAY')) return { tone: 'danger', urgent: true, label };
  if (codes.includes('NEAR_DUE') && row.days_remaining === 1) return { tone: 'waiting', urgent: true, label };
  return { tone: levelTone(row), urgent: false, label };
}

export function coverageTag(row: PurchaseTrackingCoverage): RiskTag {
  const codes = row.risks.map(item => item.code);
  const label = primaryFirst(
    row,
    row.risks.find(item => PURCHASE_NOW_CODES.includes(item.code)) ||
      row.risks.find(item => item.code.endsWith('_UNKNOWN') || item.code === 'DEMAND_CHANGED') ||
      row.risks.find(item => item.code === 'PURCHASE_UPCOMING')
  );
  const upcoming = codes.includes('PURCHASE_UPCOMING');
  if (codes.some(code => PURCHASE_NOW_CODES.includes(code))) return { tone: 'danger', urgent: true, label };
  if (codes.some(code => MISSING_DATA_CODES.includes(code)) || (upcoming && row.purchase_days_remaining === 1)) {
    return { tone: 'waiting', urgent: true, label };
  }
  return { tone: upcoming ? 'waiting' : levelTone(row), urgent: false, label };
}

export function bomTimingText(row: PurchaseTrackingCoverage): string {
  return `BOM创建：${formatDateTime(row.bom_created_at)}；BOM确认：${formatDateTime(row.bom_confirmed_at)}；采购提醒起点：${formatDateTime(row.bom_purchase_due_at)}`;
}

export function hasReturn(row: PurchaseTrackingArrival): boolean {
  return row.return_pending || (row.return_quantity !== null && !/^0(?:\.0+)?$/.test(row.return_quantity));
}

/** 同一任务、同一产品的相邻行合并首列；产品或 BOM 时间不同就分开，不能藏掉归属 */
export function taskGroupKey(row: TrackingItem): string {
  const source = row.products?.length
    ? row.products.map(item => [item.name, item.specification, item.color, item.material])
    : row.product_line_id || row.row_key;
  return JSON.stringify([
    row.purchase_scope,
    row.production_task_id,
    source,
    row.product_name,
    'bom_created_at' in row ? row.bom_created_at : null
  ]);
}

export function orderGroupKey(row: PurchaseTrackingArrival): string {
  return JSON.stringify([row.purchase_order_no, row.supplier_name, row.batch_number]);
}

/** 相邻同组的行合并成一格，返回 [行数, 列数]；被合并的行返回 [0, 0] */
export function mergedSpan<Row>(rows: Row[], rowIndex: number, key: (row: Row) => string): [number, number] {
  const current = key(rows[rowIndex]);
  if (rowIndex > 0 && key(rows[rowIndex - 1]) === current) return [0, 0];
  let end = rowIndex + 1;
  while (end < rows.length && key(rows[end]) === current) end += 1;
  return [end - rowIndex, 1];
}
