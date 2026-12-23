import type { WorkJournal } from '@/types/workJournals';
import { shanghaiDate } from '@/views/attendance/attendancePresentation';

export function shiftDay(value: string, offset: number) {
  const day = new Date(`${value}T00:00:00+08:00`);
  day.setUTCDate(day.getUTCDate() + offset);
  return shanghaiDate(day);
}

export const timestamp = (seconds: number) => new Date(seconds * 1000).toISOString();

/** 按字面匹配，搜索词里的符号不当成规则 */
export function searchPattern(keyword: string) {
  const literal = keyword.trim().replace(/[.*+?^$()|{}[\]\\]/g, '\\$&');
  return literal ? new RegExp(`(${literal})`, 'iu') : null;
}

/** 列表里的一行摘要；有搜索词时从命中的地方开始 */
export function preview(row: WorkJournal, pattern: RegExp | null) {
  if (pattern) {
    const matched = row.fields.find(field => pattern.test(field.text));
    if (matched) {
      const offset = matched.text.search(pattern);
      return `${offset > 6 ? '…' : ''}${matched.text.slice(Math.max(0, offset - 6), offset + 80)}`;
    }
  }
  return row.fields.find(field => field.text.trim())?.text.slice(0, 80) || '—';
}

/** 单数位置是命中的词 */
export function segments(text: string, pattern: RegExp | null) {
  if (!text.trim()) return ['—'];
  return pattern ? text.split(pattern) : [text];
}
