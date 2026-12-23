import type { StatusTone } from '@/components/list/status-tone';
import type { SequenceStatus } from '@/types/outreach';

const tones: Partial<Record<SequenceStatus, StatusTone>> = {
  PENDING_REVIEW: 'waiting',
  ACTIVE: 'active',
  COMPLETED: 'done'
};

export const sequenceTone = (status: SequenceStatus): StatusTone => tones[status] ?? 'neutral';
