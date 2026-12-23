import type { StatusTone } from '@/components/list/status-tone';
import type { TemplateStatus } from '@/types/outreach';

/** 已审定但还没启用的模板等人启用，所以是黄色 */
export const templateTone: Record<TemplateStatus, StatusTone> = {
  DRAFT: 'neutral',
  APPROVED: 'waiting',
  ACTIVE: 'done'
};
