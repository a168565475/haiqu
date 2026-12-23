import type { TubeMaterialRow, TubePlanDispatchBatch, TubePlanReceiptInput } from './tubeOutsourcing'

export interface SewingPlanMember {
  id: string
  product_line_id: string
  schedule_product_id: string | null
  product_name: string
  product_color_display: string
  line_number: number
  etag: string
  status: string
  order_number: string
}
export interface SewingMaterialOption extends Pick<TubeMaterialRow,
  'name' | 'material_number' | 'specification' | 'material' | 'color' | 'unit' | 'available_stock' | 'zones' | 'blockers' | 'external_supply'> {
  material_key: string
}
export interface SewingMaterialDispatch {
  material_key: string; factory_id: string; zone_id: string; quantity: string
}
export interface SewingGroupRecord {
  id: string; record_number: string; record_kind: 'DISPATCH' | 'RECEIPT'; business_date: string; client_request_id: string
  can_correct: boolean; remark: string
  products: { plan_id: string; record_id: string }[]
  materials: (SewingMaterialDispatch & { id: string; name: string; factory_name: string; zone_name: string; unit: string })[]
}
export interface SewingGroupDispatch {
  client_request_id: string; actual_dispatch_date: string; remark: string
  products: { plan_id: string; batches: TubePlanDispatchBatch[] }[]
  materials: SewingMaterialDispatch[]
}
export interface SewingGroupReceipt extends Omit<TubePlanReceiptInput,'lines'> {
  products: { plan_id: string; lines: TubePlanReceiptInput['lines'] }[]
}
export type SewingGroupCorrection = { client_request_id: string; record_kind: SewingGroupRecord['record_kind']; record_id: string } & (
  { operation: 'DELETE' } | { operation: 'UPDATE'; business_date: string; products: { record_id: string; lines: { component_identity: string; quantity: string }[] }[] }
)
export type SewingOperation = { planId: string; etag: string; requestConflict?: boolean } & (
  { kind: 'DISPATCH'; payload: SewingGroupDispatch } | { kind: 'RECEIPT'; payload: SewingGroupReceipt } | { kind: 'CORRECTION'; payload: SewingGroupCorrection }
)
