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

/** 归属的上一级：一张任务单的一款产品，它的材料挂在下面 */
export interface TaskRow {
  id: string;
  materials: TrackingItem[];
}
export type MaterialRow = TrackingItem & {
  id: string;
  isLast: boolean;
  /** 单价、金额、交期这几格往下合并几行：一套的料合成一格，第一行写行数，其余写 0 */
  setRows: number;
};
export type TrackingTableRow = TaskRow | MaterialRow;
export const isTaskRow = (row: TrackingTableRow): row is TaskRow => 'materials' in row;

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

/** 同一张任务单的同一款产品归到一起，颜色另有一列；认不出产品的行各自单列，不能藏掉归属 */
function taskKey(row: TrackingItem): string {
  const source = row.products?.length ? '' : row.product_line_id || row.row_key;
  return JSON.stringify([row.production_task_id, row.product_name, source]);
}

const setKey = (row?: TrackingItem) => (row && 'set_pricing' in row && row.set_pricing?.key) || '';

function setRows(materials: TrackingItem[], index: number): number {
  const key = setKey(materials[index]);
  if (!key) return 1;
  if (setKey(materials[index - 1]) === key) return 0;
  const end = materials.findIndex((row, position) => position > index && setKey(row) !== key);
  return (end < 0 ? materials.length : end) - index;
}

/** 接口给的是一行一个材料，这里按任务单归好，每组前面加一行任务单 */
export function trackingRows(items: TrackingItem[]): TrackingTableRow[] {
  const groups = new Map<string, TrackingItem[]>();
  for (const item of items) {
    const key = taskKey(item);
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  return [...groups].flatMap(([key, materials]) => [
    { id: `task:${key}`, materials },
    ...materials.map((item, index) => ({
      ...item,
      id: item.row_key,
      isLast: index === materials.length - 1,
      setRows: setRows(materials, index)
    }))
  ]);
}
