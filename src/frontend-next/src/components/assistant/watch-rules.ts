import type { StatusTone } from '@/components/list/status-tone';
import type { AssistantWatch, AssistantWatchStatus } from '@/types/assistant';

export const watchTones: Record<AssistantWatchStatus, StatusTone> = {
  ACTIVE: 'waiting',
  DONE: 'done',
  ENDED: 'danger',
  CANCELLED: 'neutral',
  EXPIRED: 'neutral'
};

/** 快到期了才给“再盯 30 天”：平时给了没有用，从现在起也是 30 天 */
export const endingSoon = (item: AssistantWatch) =>
  item.active && new Date(item.expires_at).getTime() - Date.now() < 2 * 24 * 3600 * 1000;
