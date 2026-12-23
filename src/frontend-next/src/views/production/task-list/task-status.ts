import type { StatusTone } from '@/components/list/status-tone';
import type {
  ProductionTaskBomStatus,
  ProductionTaskPurchaseStatus,
  ProductionTaskStatus
} from '@/types/productionTask';

export const taskStatusTone: Record<ProductionTaskStatus, StatusTone> = {
  DRAFT: 'neutral',
  PENDING_VALIDATION: 'waiting',
  READY: 'active',
  IN_PRODUCTION: 'active',
  PAUSED: 'waiting',
  COMPLETED: 'done',
  CANCELLED: 'neutral'
};

export const bomStatusTone: Record<ProductionTaskBomStatus, StatusTone> = {
  NOT_CREATED: 'neutral',
  PARTIAL: 'waiting',
  PENDING_CONFIRMATION: 'waiting',
  VERIFIED: 'active'
};

export const purchaseStatusTone: Record<ProductionTaskPurchaseStatus, StatusTone> = {
  NOT_STARTED: 'neutral',
  ORDER_DRAFT: 'neutral',
  ORDER_SUBMITTED: 'waiting',
  ORDER_PURCHASING: 'active',
  ORDER_COMPLETED: 'done'
};

export function statusOptions(pmcApproval: boolean): Array<{ value: ProductionTaskStatus; label: string }> {
  return [
    { value: 'DRAFT', label: '草稿' },
    { value: 'PENDING_VALIDATION', label: pmcApproval ? '待 PMC 确认' : '待检验' },
    { value: 'READY', label: '已接单' },
    { value: 'IN_PRODUCTION', label: '生产中' },
    { value: 'COMPLETED', label: '已完成' },
    { value: 'PAUSED', label: '已暂停' },
    { value: 'CANCELLED', label: '已取消' }
  ];
}
