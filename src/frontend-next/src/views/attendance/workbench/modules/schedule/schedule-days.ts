import type { ScheduleDay, SchedulePeriod } from '@/types/attendance';

export const dayLabels: Record<ScheduleDay['kind'], string> = { WORK: '工作', REST: '休息', UNSET: '未设置' };

export const copyDays = (days: ScheduleDay[]) => JSON.parse(JSON.stringify(days)) as ScheduleDay[];

function monthDates(month: string) {
  const [year = 0, monthNumber = 1] = month.split('-').map(Number);
  const count = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  return Array.from({ length: count }, (_, index) => `${month}-${String(index + 1).padStart(2, '0')}`);
}

/** 周一为 1，周日为 7 */
const weekdayOf = (date: string) => new Date(`${date}T00:00:00Z`).getUTCDay() || 7;

export const monthOffset = (month: string) => weekdayOf(`${month}-01`) - 1;

export function daysFromWeekdays(month: string, weekdays: number[], period: SchedulePeriod): ScheduleDay[] {
  return monthDates(month).map(date =>
    weekdays.includes(weekdayOf(date))
      ? { date, kind: 'WORK', periods: [{ ...period }] }
      : { date, kind: 'REST', periods: [] }
  );
}

export function toSeconds(text: string): number | null {
  const matched = /^(\d{2}):(\d{2})$/.exec(text);
  if (!matched) return null;
  const hours = Number(matched[1]);
  const minutes = Number(matched[2]);
  return hours <= 23 && minutes <= 59 ? hours * 3600 + minutes * 60 : null;
}

export function timeText(seconds: number) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}`;
}

export const firstPeriod = (days: ScheduleDay[]) =>
  days.find(day => day.kind === 'WORK' && day.periods.length)?.periods[0];
