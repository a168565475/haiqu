const longDateFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  weekday: 'long',
  timeZone: 'Asia/Shanghai'
});

/** 2026年11月26日星期四 */
export const longDate = (value: string) => longDateFormat.format(new Date(value));

/** 11/26 */
export const shortDay = (value: string) => value.slice(5, 10).replace('-', '/');

/** 11/01 — 11/26 */
export const dayRange = (start: string, end: string) => `${shortDay(start)} — ${shortDay(end)}`;

export const periodOptions = [
  { value: 'month', label: '本月' },
  { value: 'quarter', label: '本季' },
  { value: 'year', label: '本年' }
] as const;

export const periodName = (period: string) => periodOptions.find(item => item.value === period)?.label ?? '';
