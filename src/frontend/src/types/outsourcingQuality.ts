export type OutsourcingQualityStatus = 'PENDING' | 'CHECKED'
export type DispositionKind = 'DEFECTIVE' | 'AVAILABLE'

export interface OutsourcingQualityReceipt {
  id: string
  source_kind: string
  source_id: string
  order_id: string
  order_number: string
  receipt_number: string
  receipt_date: string
  production_task_number: string
  craft_name: string
  factory_names: string[]
  received_by_name: string
  status: OutsourcingQualityStatus
  checked_by_name: string
  checked_at: string | null
  can_confirm: boolean
  can_reopen: boolean
}

export interface OutsourcingQualityLine {
  id: string
  source_line_id: string
  product_name: string
  part_name: string
  unit: string
  factory_name: string
  zone_name: string
  received_quantity: string
  initial_defective_quantity: string
  initial_defect_reason: string
  accepted_quantity: string | null
  defective_quantity: string | null
  defect_reason: string
  target_zone_id: string | null
  target_zone_name: string
}

export interface OutsourcingQualityDetail extends OutsourcingQualityReceipt {
  etag: string
  lines: OutsourcingQualityLine[]
  disposition_zones: Record<DispositionKind, { id: string; name: string }[]>
}

export interface OutsourcingQualityConfirmation {
  id: string
  accepted_quantity: string
  defective_quantity: string
  defect_reason: string
  target_zone_id: string | null
}
