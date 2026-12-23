import type { NumberRule } from '@/types/referenceData';

/** 按规则拼一个示例编号，日期固定用 2026-08-20 */
export function formatExample(rule: NumberRule): string {
  if (!rule.is_configured) return '未配置';
  const date = { NONE: '', YEAR: '2026', MONTH: '202608', DAY: '20260820' }[rule.date_granularity];
  return rule.format_pattern
    .replace('{prefix}', rule.prefix)
    .replace('{date}', date)
    .replace('{short_date}', '260820')
    .replace('{sequence}', '1'.padStart(rule.sequence_padding, '0'));
}

export function dateGranularityLabel(value: NumberRule['date_granularity']): string {
  return { NONE: '无', YEAR: '年份', MONTH: '年月', DAY: '年月日' }[value];
}
