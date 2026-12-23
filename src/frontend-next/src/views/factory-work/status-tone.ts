import type { StatusTone } from '@/components/list/status-tone';
import type { FactoryWorkStatus } from '@/types/factoryWork';

export const workTone: Record<FactoryWorkStatus, StatusTone> = {
  PENDING: 'waiting',
  IN_PROGRESS: 'active',
  BLOCKED: 'danger',
  SUBMITTED: 'waiting',
  COMPLETED: 'done'
};
