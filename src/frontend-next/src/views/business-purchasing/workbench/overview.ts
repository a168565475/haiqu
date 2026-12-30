import type { BizWorkbench, PlannedBill, PlannedGoods } from '@/types/businessPurchasing';

const DAY = 86_400_000;
export const addDays = (day: string, count: number) =>
  new Date(Date.parse(day) + count * DAY).toISOString().slice(0, 10);
export const daysBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / DAY);

export type PeriodKey = 'late' | 'week' | 'fortnight' | 'main' | 'all';
export interface Period {
  key: PeriodKey;
  label: string;
  /** 算到哪天为止，含这天；null 是全部，连没定日期的也算 */
  until: string | null;
  orders: number;
  quantity: number;
  goods: number;
  bills: number;
}

/** 离过年还有四个月以内，看“年前”；别的时候看下个月底前 */
function mainPeriod({ as_of: today, new_year: newYear }: BizWorkbench) {
  if (newYear && daysBetween(today, newYear) <= 120 && daysBetween(today, newYear) > 15)
    return { label: '年前', until: addDays(newYear, -1) };
  const [year, month] = today.split('-').map(Number);
  const end = new Date(Date.UTC(year, month + 1, 0)).toISOString().slice(0, 10);
  return { label: `${Number(end.slice(5, 7))} 月底前`, until: end };
}

const within = (on: string | null, until: string | null) => until === null || (on !== null && on <= until);
const total = (rows: { amount: string }[]) => rows.reduce((sum, row) => sum + Number(row.amount), 0);

/** 五个时间段，每段都从现在算到那天，过了交期还没出的也在里面 */
export function periodsOf(data: BizWorkbench): Period[] {
  const { as_of: today } = data;
  const ends: { key: PeriodKey; label: string; until: string | null }[] = [
    { key: 'late', label: '过了交期', until: addDays(today, -1) },
    { key: 'week', label: '7 天内', until: addDays(today, 7) },
    { key: 'fortnight', label: '15 天内', until: addDays(today, 15) },
    { key: 'main', ...mainPeriod(data) },
    { key: 'all', label: '全部', until: null }
  ];
  return ends.map(({ key, label, until }) => {
    const goods = data.goods.filter(row => within(row.on, until));
    return {
      key,
      label,
      until,
      orders: new Set(goods.map(row => row.order)).size,
      quantity: goods.reduce((sum, row) => sum + row.quantity, 0),
      goods: total(goods),
      bills: total(data.bills.filter(row => within(row.on, until)))
    };
  });
}

export interface Mark<Row> {
  key: string;
  /** 在轴上的位置，百分比；过期、太远、没定日期的不在轴上，各放一边 */
  at: number | null;
  side: 'late' | 'far' | 'open' | null;
  on: string | null;
  amount: number;
  /** 相对最高的那根，0～100 */
  height: number;
  rows: Row[];
}
export interface Timeline {
  days: number;
  months: { label: string; at: number }[];
  newYear: number | null;
  goods: Mark<PlannedGoods>[];
  bills: Mark<PlannedBill>[];
}

const LONGEST = 120;

/** 从今天往后的一条日子轴：货在上、钱在下，同一把尺子，才比得出哪几天要出货、哪几天要付钱 */
export function timelineOf(data: BizWorkbench): Timeline {
  const { as_of: today, new_year: newYear } = data;
  const dates = [...data.goods, ...data.bills].flatMap(row => row.on ?? []);
  const last = Math.max(30, ...dates.map(on => daysBetween(today, on)));
  const days = Math.min(last + 3, LONGEST);
  const place = (on: string | null): Pick<Mark<never>, 'at' | 'side'> => {
    if (on === null) return { at: null, side: 'open' };
    const offset = daysBetween(today, on);
    if (offset < 0) return { at: null, side: 'late' };
    return offset > days ? { at: null, side: 'far' } : { at: ((offset + 0.5) / (days + 1)) * 100, side: null };
  };
  function marks<Row extends { on: string | null; amount: string }>(rows: Row[]): Mark<Row>[] {
    const found = new Map<string, Mark<Row>>();
    for (const row of rows) {
      const { at, side } = place(row.on);
      const key = side ?? row.on!;
      const mark = found.get(key) ?? { key, at, side, on: side ? null : row.on, amount: 0, height: 0, rows: [] };
      mark.amount += Number(row.amount);
      mark.rows.push(row);
      found.set(key, mark);
    }
    return [...found.values()].sort((a, b) => (a.at ?? 0) - (b.at ?? 0));
  }
  const goods = marks(data.goods);
  const bills = marks(data.bills);
  const top = Math.max(1, ...goods.map(row => row.amount), ...bills.map(row => row.amount));
  for (const mark of [...goods, ...bills]) mark.height = (mark.amount / top) * 100;

  const months: Timeline['months'] = [];
  for (let offset = 1; offset <= days; offset += 1) {
    const day = addDays(today, offset);
    // 紧挨着“今天”的那个月写不下
    if (day.endsWith('-01') && offset / days > 0.06)
      months.push({ label: `${Number(day.slice(5, 7))}月`, at: (offset / (days + 1)) * 100 });
  }
  const toNewYear = newYear ? daysBetween(today, newYear) : Infinity;
  return { days, months, newYear: toNewYear <= days ? (toNewYear / (days + 1)) * 100 : null, goods, bills };
}

/** 大数写成万，一眼看得出多少；不到一万的写全 */
export function wan(value: number): string {
  if (Math.abs(value) < 10_000) return Math.round(value).toLocaleString('zh-CN');
  const digits = Math.abs(value) >= 1_000_000 ? 0 : 1;
  return `${(value / 10_000).toLocaleString('zh-CN', { maximumFractionDigits: digits })}万`;
}

/** 还欠哪几家的多 */
export function owingBySupplier(bills: PlannedBill[]) {
  const found = new Map<string, { key: string; name: string; amount: number; orders: Set<string> }>();
  for (const bill of bills) {
    const row = found.get(bill.supplier) ?? {
      key: bill.supplier,
      name: bill.supplier_name || '还没选供应商',
      amount: 0,
      orders: new Set<string>()
    };
    row.amount += Number(bill.amount);
    row.orders.add(bill.order);
    found.set(bill.supplier, row);
  }
  return [...found.values()].sort((a, b) => b.amount - a.amount);
}
