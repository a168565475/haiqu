import type { StatusTone } from '@/components/list/status-tone';

const tones: Record<string, StatusTone> = {
  REPLY: 'done',
  AUTO_REPLY: 'active',
  BOUNCE: 'danger',
  UNSUBSCRIBE: 'waiting',
  COMPLAINT: 'danger'
};

/** 收到的邮件：分类颜色 */
export const inboundTone = (category: string): StatusTone => tones[category] ?? 'neutral';
