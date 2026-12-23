import type { StatusTone } from '@/components/list/status-tone';

type ActiveStatus = 'ACTIVE' | 'INACTIVE';

export const statusText = (value: ActiveStatus) => (value === 'ACTIVE' ? '启用' : '停用');

export const activeTag = (value: ActiveStatus): { label: string; tone: StatusTone } => ({
  label: statusText(value),
  tone: value === 'ACTIVE' ? 'done' : 'neutral'
});
