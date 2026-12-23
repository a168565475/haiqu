import type { StatusTone } from '@/components/list/status-tone';
import type { SearchChannel, SearchRun, XfindlyAccount } from '@/types/outreach';

export const channelStates: Record<string, { label: string; tone: StatusTone }> = {
  READY: { label: '可用', tone: 'done' },
  LINK: { label: '已启用', tone: 'done' },
  DISABLED: { label: '未启用', tone: 'neutral' },
  PAUSED: { label: '已暂停', tone: 'danger' },
  NOT_READY: { label: '未就绪', tone: 'waiting' },
  LIMIT: { label: '已到上限', tone: 'waiting' }
};
export const channelState = (state: string) => channelStates[state] ?? { label: state, tone: 'neutral' as const };

export const runTones: Record<SearchRun['status'], StatusTone> = {
  QUEUED: 'neutral',
  RUNNING: 'active',
  DONE: 'done',
  FAILED: 'danger',
  SKIPPED: 'waiting'
};

export const resultTones: Record<string, StatusTone> = {
  CREATED: 'done',
  DUPLICATE: 'neutral',
  EXCLUDED: 'waiting',
  UNSOURCED: 'danger',
  INVALID: 'danger'
};

export const isActiveRun = (run: SearchRun) => run.status === 'QUEUED' || run.status === 'RUNNING';

export function money(value: string | null | undefined) {
  return value === null || value === undefined ? '—' : `$${Number(value).toFixed(2)}`;
}

/** 本月花费：按家、按点计费的渠道没有金额 */
export function channelCost(channel: SearchChannel) {
  if (channel.oauth) return `${channel.usage.month_credits ?? 0} 家`;
  if (channel.credential_fields?.length) return `${channel.usage.month_credits ?? 0} 点`;
  return channel.automated ? money(channel.usage.month_cost_usd) : '—';
}

export function quotaText({ quota }: XfindlyAccount) {
  const { remaining, limit } = quota || {};
  return remaining === null || remaining === undefined ? '—' : `${remaining} / ${limit ?? '—'}`;
}

export function runMethod(run: SearchRun) {
  if (run.kind === 'LOOKALIKE') return '找同类';
  return run.kind === 'GUIDED' ? '指令搜索' : run.trigger_label;
}

export const seedNames = (run: SearchRun) => run.seeds.map(seed => seed.name).join('、');

export function runTitle(run: SearchRun) {
  if (run.kind === 'LOOKALIKE') return `找同类 · ${run.market} · ${seedNames(run)}`;
  if (run.kind === 'GUIDED') return [run.market, run.direction_label, run.product].filter(Boolean).join(' · ');
  return [run.market, run.product, run.buyer_type].filter(Boolean).join(' · ');
}

export const runFilename = (run: SearchRun) =>
  `搜索结果 ${runTitle(run).replace(/[\\/:*?"<>|]/g, '')} ${run.created_at.slice(0, 10)}.xlsx`;

/** 搜索设置里存的是英文词，按内置词表配上中文；自己加的词没有中文 */
export function withChinese(words: string[], catalog: Array<{ value: string; zh: string }>) {
  const names = new Map(catalog.map(item => [item.value.toLowerCase(), item.zh]));
  return words.map(value => ({ value, zh: names.get(value.toLowerCase()) || '' }));
}

export const splitWords = (value: string | undefined) =>
  (value || '')
    .split(',')
    .map(word => word.trim())
    .filter(Boolean);
