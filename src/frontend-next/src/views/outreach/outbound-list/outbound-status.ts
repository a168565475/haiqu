import type { StatusTone } from '@/components/list/status-tone';

const tones: Record<string, StatusTone> = {
  QUEUED: 'active',
  SENDING: 'active',
  SENT: 'done',
  FAILED: 'danger',
  BLOCKED: 'waiting',
  CANCELLED: 'neutral'
};

export const outboundTone = (status: string): StatusTone => tones[status] ?? 'neutral';
