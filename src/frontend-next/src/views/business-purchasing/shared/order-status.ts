import type { StatusTone } from '@/components/list/status-tone';
import type { OrderStatus } from '@/types/businessPurchasing';

export const orderTone: Record<OrderStatus, StatusTone> = {
  DRAFT: 'neutral',
  ACTIVE: 'active',
  COMPLETED: 'done',
  CANCELLED: 'neutral'
};
export const STATUS_OPTIONS: { value: OrderStatus; label: string }[] = [
  { value: 'DRAFT', label: '草稿' },
  { value: 'ACTIVE', label: '进行中' },
  { value: 'COMPLETED', label: '已完成' },
  { value: 'CANCELLED', label: '已取消' }
];
