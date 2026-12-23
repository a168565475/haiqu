/** 2026-12-23 → 12-23 */
export const shortDate = (date: string | null | undefined) => date?.slice(5) || '—';

const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false
});
export const clockTime = (time: string | Date) => clock.format(new Date(time));

export const withUnit = (quantity: number | null, unit: string) =>
  quantity === null ? '—' : `${quantity} ${unit}`.trim();

export const percentOf = (value: number, base: number) => Number(((value / base) * 100).toFixed(2));
