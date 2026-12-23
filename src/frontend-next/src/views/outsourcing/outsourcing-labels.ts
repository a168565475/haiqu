import type { StatusTone } from '@/components/list/status-tone';
import type { UnifiedOutsourcingStatus } from '@/types/unifiedOutsourcing';

const statusTones: Record<UnifiedOutsourcingStatus, StatusTone> = {
  PENDING_DISPATCH: 'waiting',
  PROCESSING: 'active',
  COMPLETED: 'done',
  CANCELLED: 'neutral'
};

export const outsourcingStatusTag = (row: { status: UnifiedOutsourcingStatus; status_display: string }) => ({
  label: row.status_display,
  tone: statusTones[row.status]
});
