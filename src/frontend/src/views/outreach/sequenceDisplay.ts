import type { SequenceStatus } from '@/types/outreach'

type TagType = 'primary' | 'success' | 'info' | 'warning' | 'danger'

const statusTypes: Record<SequenceStatus, TagType> = {
  DRAFTING: 'info',
  PENDING_REVIEW: 'warning',
  ACTIVE: 'primary',
  PAUSED: 'info',
  COMPLETED: 'success',
  STOPPED: 'info',
  LEGACY_ACTIVE: 'info',
}

export function sequenceStatusType(status: SequenceStatus | string): TagType {
  return statusTypes[status as SequenceStatus] ?? 'info'
}

export const valueLabels: Record<string, string> = {
  brand: '对方品牌',
  product_category: '对方在卖的品类',
  buyer_need: '对方的需求',
  custom_paragraph: '定制段落',
}

export const valueLimits: Record<string, number> = {
  brand: 60,
  product_category: 80,
  buyer_need: 120,
  custom_paragraph: 600,
}
