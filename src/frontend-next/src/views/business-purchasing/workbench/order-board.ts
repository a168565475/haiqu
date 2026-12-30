import type { WorkbenchOrder, WorkbenchStepKey } from '@/types/businessPurchasing';

export const STEPS: { key: WorkbenchStepKey; label: string }[] = [
  { key: 'supplier', label: '选供应商' },
  { key: 'contract', label: '出合同' },
  { key: 'signed', label: '盖章' },
  { key: 'review', label: '审核' },
  { key: 'pay', label: '付款' },
  { key: 'ship', label: '出货' },
  { key: 'invoice', label: '收票' }
];
const PAPER: WorkbenchStepKey[] = ['supplier', 'contract', 'signed', 'review'];

export interface BoardRow extends WorkbenchOrder {
  /** 离交期还有几天，过了是负数；没定交期是 null */
  left: number | null;
}
export interface BoardGroup {
  key: string;
  title: string;
  rows: BoardRow[];
}

const DAY = 86_400_000;
type Test = (row: BoardRow) => boolean;
const between =
  (from: number, to: number): Test =>
  ({ left }) =>
    left !== null && left >= from && left <= to;
/** 从上到下看是哪一段，先对上的算 */
const RANGES: { key: string; title: string; has: Test }[] = [
  { key: 'paper', title: '合同没办好', has: row => PAPER.some(key => row.steps[key].state === 'now') },
  { key: 'shipped', title: '货出完了', has: row => row.steps.ship.state === 'done' },
  { key: 'late', title: '过了交期', has: between(-Infinity, -1) },
  { key: 'week', title: '7 天内交货', has: between(0, 7) },
  { key: 'fortnight', title: '8 到 15 天', has: between(8, 15) },
  { key: 'month', title: '16 到 30 天', has: between(16, 30) },
  { key: 'later', title: '30 天以后', has: between(31, Infinity) },
  { key: 'open', title: '没定交期', has: () => true }
];
const ORDER = ['paper', 'late', 'week', 'fortnight', 'month', 'later', 'open', 'shipped'];

const waitingAt = (row: WorkbenchOrder, step: WorkbenchStepKey) => row.steps[step].state === 'now';

/** 每一步卡着几张 */
export const stepCounts = (rows: WorkbenchOrder[]) =>
  Object.fromEntries(STEPS.map(({ key }) => [key, rows.filter(row => waitingAt(row, key)).length])) as Record<
    WorkbenchStepKey,
    number
  >;

/** 分段排好；选了哪一步就只留卡在那一步的 */
export function boardGroups(rows: WorkbenchOrder[], today: string, step?: WorkbenchStepKey): BoardGroup[] {
  const found = new Map<string, BoardRow[]>();
  for (const order of step ? rows.filter(row => waitingAt(row, step)) : rows) {
    const left = order.delivery_on ? Math.round((Date.parse(order.delivery_on) - Date.parse(today)) / DAY) : null;
    const row = { ...order, left };
    const { key } = RANGES.find(range => range.has(row))!;
    found.set(key, [...(found.get(key) ?? []), row]);
  }
  return ORDER.filter(key => found.has(key)).map(key => ({
    key,
    title: RANGES.find(range => range.key === key)!.title,
    rows: found.get(key)!
  }));
}

export function daysLeft(left: number | null): string {
  if (left === null) return '';
  if (left < 0) return `过 ${-left} 天`;
  return left === 0 ? '今天' : `还有 ${left} 天`;
}
