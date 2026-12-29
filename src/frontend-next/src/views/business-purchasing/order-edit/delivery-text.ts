import type { DeliveryKind } from '@/types/businessPurchasing';

/** 交期只有一个空，打什么认什么；认不出的原样印在合同上 */
export interface DeliveryReading {
  kind: DeliveryKind;
  /** 固定日期，或写文字时用来提醒的大概日期 */
  on: string | null;
  days: number | null;
  text: string;
  /** 分几批 */
  count: number;
}

const pad = (value: number) => String(value).padStart(2, '0');

function realDate(year: number, month: number, day: number): string | null {
  const date = new Date(Date.UTC(year, month - 1, day));
  if (date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return `${year}-${pad(month)}-${pad(day)}`;
}

/** 没写年份就取签约那天以后最近的一次 */
function nextDate(since: string, year: string | undefined, [month, day]: [number, number]): string | null {
  if (year) return realDate(Number(year.length === 2 ? `20${year}` : year), month, day);
  const start = Number(since.slice(0, 4));
  const thisYear = realDate(start, month, day);
  return thisYear && thisYear >= since ? thisYear : realDate(start + 1, month, day);
}

const DATE = /^(?:(\d{4}|\d{2})[-./年])?(\d{1,2})[-./月](\d{1,2})[日号]?(?:之?前)?(?:完货|交货|发货|出货)?$/;
const DAYS = /^(\d{1,3})天?(?:内|后|以内)?(?:完货|交货|发货|出货)?$/;
const BATCHES = /^分?(?:([\d一二两三四五六七八九十]{1,2}))?批(?:交货|发货|出货|完货)?$/;
const MONTH = /(?:(\d{4})年)?(\d{1,2})月(?:(\d{1,2})[日号]|(初|上旬|中旬|底|末|下旬))?/;
const NUMERALS = '一二三四五六七八九十';

function batchCount(text: string | undefined): number {
  if (!text) return 2;
  if (/^\d+$/.test(text)) return Number(text);
  return text === '两' ? 2 : NUMERALS.indexOf(text) + 1;
}

/** 从“3月左右”这样的话里估一天，只用来提醒 */
function roughDate(text: string, since: string): string | null {
  const found = MONTH.exec(text);
  if (!found) return null;
  const [, year, month, day, part] = found;
  if (Number(month) < 1 || Number(month) > 12) return null;
  if (day) return nextDate(since, year, [Number(month), Number(day)]);
  if (part && '底末下旬'.includes(part)) {
    // 先用 28 号定年份，再取那个月最后一天
    const inMonth = nextDate(since, year, [Number(month), 28]);
    if (!inMonth) return null;
    const last = new Date(Date.UTC(Number(inMonth.slice(0, 4)), Number(month), 0)).getUTCDate();
    return `${inMonth.slice(0, 8)}${pad(last)}`;
  }
  return nextDate(since, year, [Number(month), part === '初' || part === '上旬' ? 5 : 15]);
}

/** 只认日期，认不出返回 null */
export function readDate(input: string, since: string): string | null {
  const date = DATE.exec(input.replace(/\s+/g, ''));
  return date && nextDate(since, date[1], [Number(date[2]), Number(date[3])]);
}

export function readDelivery(input: string, since: string): DeliveryReading | null {
  const written = input.trim();
  const text = written
    .replace(/\s+/g, '')
    .replace(/[／]/g, '/')
    .replace(/[．。]$/, '')
    .replace(/．/g, '.');
  if (!text) return null;
  const empty = { on: null, days: null, text: '', count: 0 };

  const on = readDate(text, since);
  if (on) return { ...empty, kind: 'DATE', on };
  const days = DAYS.exec(text);
  if (days && Number(days[1]) > 0) return { ...empty, kind: 'AFTER_READY', days: Number(days[1]) };
  const batches = BATCHES.exec(text);
  if (batches) {
    const count = batchCount(batches[1]);
    if (count > 0) return { ...empty, kind: 'BATCHES', count: Math.min(count, 60) };
  }
  return { ...empty, kind: 'TEXT', text: written, on: roughDate(text, since) };
}
