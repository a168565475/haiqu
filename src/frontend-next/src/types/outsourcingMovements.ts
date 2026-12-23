import type { TaskProductDetail } from './taskProducts'
export type OutsourcingMovementDirection = 'dispatch' | 'receipt'
export type OutsourcingMovementProcess = 'SEWING' | 'SCREEN_PRINTING'

export interface OutsourcingMovementRow {
  products?: TaskProductDetail[]
  id: string
  task_number: string
  business_date: string
  process: OutsourcingMovementProcess
  factory_name: string
  item_name: string
  quantity: string
  unit: string
  order_number?: string
  shared_color?: string
  voucher_number: string
  direct_transfer: boolean
}
