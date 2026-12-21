import type { OutsourcingCraftOption, OutsourcingFactoryOption } from './outsourcing'
import type { TubePlanSummary } from './tubeOutsourcing'

export type UnifiedOutsourcingSourceKind = 'RAW_PIPE' | 'PUBLIC_SEMI' | 'TUBE_METAL' | 'PUBLIC_CUTTING' | 'SEWING' | 'CUTTING' | 'PUBLIC_PIECE' | 'PUBLIC_PART' | 'PROCESSOR'
export type UnifiedOutsourcingSourceGroup = 'RAW' | 'TUBE_PUBLIC' | 'TUBE_METAL' | 'CUTTING_PUBLIC' | 'SEWING' | 'CUTTING' | 'PUBLIC_PIECE' | 'PUBLIC_PART' | 'PROCESSOR'
export type UnifiedOutsourcingStatus = 'PENDING_DISPATCH' | 'PROCESSING' | 'COMPLETED' | 'CANCELLED'

export interface OutsourcingQuantitySummary {
  quantity: string
  unit: string
}

export interface UnifiedOutsourcingOrder {
  id: string
  order_number: string
  schedule_id: string
  schedule_number: string
  production_task_number: string
  craft: OutsourcingCraftOption
  status_display: string
  product: Record<string, string | null>
  product_count: number
  processing_count: number
  returned_processing_count: number | null
  factory_names: string[]
  factory_count: number
  factory_allocated_quantity: string | null
  factory_allocated_unit: string | null
  factory_allocation_count: number | null
  factory_returned_quantity: number | null
  factory_remaining_quantity: number | null
  updated_at: string
  sewing_products?: import('./sewingPlanOperations').SewingPlanMember[]
  is_plan?: boolean
  part_flow?: boolean
  fees_deferred?: boolean
  dispatch_required?: boolean
  bom_quantities?: OutsourcingQuantitySummary[]
  plan_summary?: TubePlanSummary
  warehouse_actions?: ('dispatch' | 'return')[]
  record_type: 'TUBE'
  row_key: string
  source_kind: UnifiedOutsourcingSourceKind
  source_label: string
  status: UnifiedOutsourcingStatus
  delivery_date: string | null
  planned_amount: string | null
  dispatched_quantities: OutsourcingQuantitySummary[]
  returned_quantities: OutsourcingQuantitySummary[]
  detail_access: 'TUBE' | 'CUT_PIECE_PRINTING'
  receipt_state?: 'NOT_RECEIVED' | 'RECORDED' | 'MISSING'
  shortage_quantities?: OutsourcingQuantitySummary[]
}

export interface UnifiedOutsourcingOptions {
  crafts: OutsourcingCraftOption[]
  factories: OutsourcingFactoryOption[]
  statuses: Array<{ value: UnifiedOutsourcingStatus; label: string }>
  source_groups?: Array<{ value: UnifiedOutsourcingSourceGroup; label: string }>
}
