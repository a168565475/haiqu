import type { StatusTone } from '@/components/list/status-tone';
import type { OrderStage } from '@/types/businessPurchasing';

/** 一张单走到哪一步；顺序就是办事的顺序，和后端 stages.py 一致 */
export const STAGE_OPTIONS: { value: OrderStage; label: string }[] = [
  { value: 'DRAFT', label: '草稿' },
  { value: 'NO_SUPPLIER', label: '待选供应商' },
  { value: 'NO_CONTRACT', label: '待出合同' },
  { value: 'TO_SIGN', label: '待盖章' },
  { value: 'TO_REVIEW', label: '待审核' },
  { value: 'REJECTED', label: '审核退回' },
  { value: 'PAYABLE', label: '可以付款' },
  { value: 'RUNNING', label: '进行中' },
  { value: 'COMPLETED', label: '已完成' },
  { value: 'CANCELLED', label: '已取消' }
];
export const stageTone: Record<OrderStage, StatusTone> = {
  DRAFT: 'neutral',
  NO_SUPPLIER: 'waiting',
  NO_CONTRACT: 'waiting',
  TO_SIGN: 'waiting',
  TO_REVIEW: 'waiting',
  REJECTED: 'danger',
  PAYABLE: 'active',
  RUNNING: 'active',
  COMPLETED: 'done',
  CANCELLED: 'neutral'
};
