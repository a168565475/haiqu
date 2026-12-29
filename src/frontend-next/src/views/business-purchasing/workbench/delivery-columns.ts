import type { WorkbenchDelivery } from '@/types/businessPurchasing';

export interface DeliveryRow extends WorkbenchDelivery {
  /** 离交期还有几天，过了是负数；交期没起算是 null */
  left: number | null;
}
export interface DeliveryColumn {
  key: string;
  title: string;
  rows: DeliveryRow[];
}

const DAY = 86_400_000;
const RANGES: { key: string; title: string; has: (left: number | null) => boolean }[] = [
  { key: 'late', title: '过了交期', has: left => left !== null && left < 0 },
  { key: 'week', title: '7 天内', has: left => left !== null && left >= 0 && left <= 7 },
  { key: 'fortnight', title: '8 到 15 天', has: left => left !== null && left > 7 && left <= 15 },
  { key: 'month', title: '16 到 30 天', has: left => left !== null && left > 15 && left <= 30 },
  { key: 'later', title: '30 天以后', has: left => left !== null && left > 30 },
  { key: 'open', title: '还没起算', has: left => left === null }
];

export function deliveryColumns(rows: WorkbenchDelivery[], today: string): DeliveryColumn[] {
  const dated = rows.map(row => ({
    ...row,
    left: row.delivery_on ? Math.round((Date.parse(row.delivery_on) - Date.parse(today)) / DAY) : null
  }));
  return RANGES.map(({ key, title, has }) => ({ key, title, rows: dated.filter(row => has(row.left)) }));
}

export function daysLeft(left: number | null): string {
  if (left === null) return '';
  if (left < 0) return `过 ${-left} 天`;
  return left === 0 ? '今天' : `${left} 天`;
}
