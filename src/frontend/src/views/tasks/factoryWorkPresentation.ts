import type { FactoryWork, FactoryWorkStatus } from '@/types/factoryWork'

export const workStatus: Record<FactoryWorkStatus, string> = {
  PENDING: '待接单', IN_PROGRESS: '进行中', BLOCKED: '遇到阻碍', SUBMITTED: '待厂长验收', COMPLETED: '已完成',
}
export const workPriority: Record<FactoryWork['priority'], string> = { NORMAL: '普通', HIGH: '高', URGENT: '紧急' }
export const statusTone = {
  PENDING: 'warning', IN_PROGRESS: 'primary', BLOCKED: 'danger', SUBMITTED: 'warning', COMPLETED: 'success',
} as const
