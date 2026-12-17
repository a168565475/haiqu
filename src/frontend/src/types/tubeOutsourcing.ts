import type { OutsourcingQualityStatus } from './outsourcingQuality'
import type { ProcessingMaterialPair } from './processingMaterial'
import type { MaterialSelectionSnapshot } from './materialCatalog'
import type { OutsourcingFactoryOption } from './outsourcing'

export type TubeSourceKind = 'METAL' | 'PUBLIC_SEMI' | 'RAW_PIPE' | 'PUBLIC_CUTTING' | 'SEWING' | 'CUTTING' | 'PUBLIC_PIECE' | 'PUBLIC_PART' | 'PROCESSOR'
export type OutsourcingPriceUnit = 'PIECE' | 'SQUARE_METER'

export interface CuttingAttributes {
  unit?: string
  pieces_per_set?: string | null
  fabric_material?: string
  fabric_specification?: string
  fabric_color?: string
  completed_craft_name?: string
}

export interface TubeProduct {
  craft_ids?: string[]
  line_number: number
  product_color_display: string
  active_sewing_plan?: { id: string | null; order_number: string | null } | null
  id: string
  schedule_product_id: string | null
  schedule_number: string
  product_number: string
  item_number: string
  product_name: string
  quantity: string
  unit: string
  color: string
  specification: string
  specification_display: string
  material: string
  image_file_id: string | null
  image_url: string
}
export interface TubeTask { id: string; task_number: string; order_number: string; products: TubeProduct[] }
export type TubeFactory = Pick<OutsourcingFactoryOption, 'id' | 'name' | 'remark'>
export interface TubeZone {
  id: string; name: string; warehouse_id: string; warehouse_name: string
  warehouse_type: 'MATERIAL' | 'SEMI_FINISHED'
}
export interface TubeOptions {
  crafts?: Array<{ id: string; name: string; outsourcing_code: 'POWDER_COATING' | 'EMBROIDERY' | 'SCREEN_PRINTING' | 'CUTTING' | 'SEWING' }>
  tasks: TubeTask[]
  factories: TubeFactory[]
  zones: TubeZone[]
  source_kinds: Array<{ value: TubeSourceKind; label: string }>
}
export interface TubeSourceRow extends CuttingAttributes, ProcessingMaterialPair {
  fabric_plan_part_key?: string | null
  powder_stock_key?: string | null
  powder_specification?: string
  input_stock_key?: string | null
  pool_available?: string | null
  parent_name?: string
  stock_zones?: Array<{ zone_id: string; available_quantity: string }>
  purchase_reference?: {
    quantity: string | null; unit: '支' | '套'
    purchased_quantity: string | null; purchase_unit: string; conversion_note: string
  }
  processing_not_enabled_reason?: string
  current_reported_minimum?: string | null
  operations?: TubeReportOperation[]
  component_identity: string; bom_line_id: string; part_name: string; material: string
  unit_area_sqm?: string | null
  specification: string; thickness: string; cutting_length_mm: string; raw_color: string; spray_color: string
  order_required: string; stock_quantity: string | null; stock_unit: string | null; max_quantity: string
  pieces_per_bar: string | null; raw_bar_length_m: string | null; blockers: string[]
}
export interface TubeMaterialZone {
  zone_id: string; zone_name: string; warehouse_id: string; warehouse_name: string; available_quantity: string
}
export interface TubeMaterialRow {
  external_supply?: boolean
  material_catalog_id?: string | null
  material_selection_snapshot?: MaterialSelectionSnapshot | Record<string, never> | null
  bom_line_id: string; material_number: string; name: string; specification: string; material: string; color: string
  unit: string; required_quantity: string; outsourcing_issued_quantity?: string; order_remaining: string; available_stock: string; max_quantity: string
  blockers: string[]; zones: TubeMaterialZone[]
}
export interface TubeMaterialInput {
  bom_line_id: string; factory_id: string; quantity: string; zone_id: string
}
export interface TubePlannedMaterialInput extends Omit<TubeMaterialInput, 'zone_id'> { zone_id?: string }
export interface TubeMaterialDetail extends Omit<TubeMaterialRow, 'required_quantity' | 'order_remaining' | 'available_stock' | 'max_quantity' | 'blockers' | 'zones'> {
  unit_consumption?: string | null
  id: string; component_identity: string | null; order_line_id: string | null; part_name: string; factory_id: string; factory_name: string
  quantity: string; zone_id: string; zone_name: string; warehouse_id: string; warehouse_name: string
}
export interface TubeSourceContext {
  screen_print_pieces?: boolean
  sewing_print_sources?: boolean
  internal_sewing_factory_id?: string | null
  part_flow?: boolean; sewing_inputs?: boolean; fees_deferred?: boolean
  inputs?: TubePieceSource[]
  category?: 'tube' | 'cutting'; craft_id?: string; material_category?: string; output_unit?: string
  source_revision: string; source_kind: TubeSourceKind; schedule_product_id: string | null; product_line_id: string
  task_id: string; task_number: string; order_number: string; schedule_number: string
  product_number: string; item_number: string; product_name: string; quantity: string; unit: string; color: string
  specification: string; specification_display: string; material: string; image_file_id: string | null; image_url: string
  craft_name: string; zone_id: string | null; ready: boolean; blockers: string[]
  tasks: TubeTask[]; factories: TubeFactory[]; zones: TubeZone[]; rows: TubeSourceRow[]
  material_rows?: TubeMaterialRow[]; material_source_revision?: string
}
export type TubeProductReference =
  | { schedule_product_id: string; product_line_id?: never }
  | { product_line_id: string; schedule_product_id?: never }

interface TubeOrderFields {
  is_plan?: boolean
  craft_id?: string
  client_request_id: string; source_revision: string; source_kind: TubeSourceKind
  zone_id: string | null; planned_dispatch_date: string; expected_return_date: string; remark: string
  lines: Array<{ component_identity: string; quantity: string; factory_id: string; expected_return_date?: string; price_unit?: OutsourcingPriceUnit; unit_price: string | null }>
  materials?: TubePlannedMaterialInput[]; material_source_revision?: string
}
export type OutsourcingPlanProductInput = Pick<TubeOrderFields, 'source_revision' | 'source_kind' | 'lines'> & TubeProductReference
export type TubeOrderInput = TubeOrderFields & TubeProductReference & { products?: OutsourcingPlanProductInput[] }
// 已提交但结果未知的旧请求须按原内容核对，不能补价或重写五金的绑定方式。
export type TubePendingOrderInput = Omit<TubeOrderFields, 'lines' | 'materials'> & TubeProductReference & {
  products?: OutsourcingPlanProductInput[]
  lines: Array<{ component_identity: string; quantity: string; factory_id: string; expected_return_date?: string; price_unit?: OutsourcingPriceUnit; unit_price?: string | null }>
  materials?: Array<TubePlannedMaterialInput | { bom_line_id: string; component_identity: string; quantity: string; zone_id: string }>
}
export interface TubeOrderResult {
  is_plan?: boolean
  plan_id?: string | null
  category?: 'tube' | 'cutting'; craft_id?: string; craft_name?: string; output_unit?: string
  id: string; order_number: string; status: string; version: number; etag: string; created: boolean
  client_request_id: string; source_kind: TubeSourceKind; schedule_product_id: string | null; product_line_id: string
  planned_dispatch_date: string; expected_return_date: string; total_quantity: string
  total_stock_quantity: string | null; total_meters: string | null
  total_area_sqm: string | null
  planned_amount: string | null
}

export interface TubeReportOperation {
  work_item_id: string
  operation_id: string
  name: string
  scheme_id: string
  scheme_revision: number | string
  scheme_number?: string
  scheme_version?: number | string
  quantity: string
}
export interface TubeDetailLine extends CuttingAttributes, ProcessingMaterialPair {
  parent_name?: string
  fabric_plan_part_key?: string | null
  powder_stock_key?: string | null
  powder_specification?: string
  expected_return_date?: string
  transferred_quantity?: string
  received_amount?: string | null
  has_unknown_receipt_amount?: boolean
  purchase_reference?: TubeSourceRow['purchase_reference']
  bom_quantity?: string
  dispatched_quantity?: string
  received_quantity?: string
  receivable_quantity?: string
  pieces_per_product?: string | null
  tube_diameter?: string | null
  order_required?: string | null
  id: string
  component_identity: string
  part_name: string
  factory_id: string
  factory_name: string
  quantity: string
  price_unit: OutsourcingPriceUnit
  unit_area_sqm: string | null
  line_area_sqm: string | null
  unit_price: string | null
  planned_amount: string | null
  stock_quantity: string | null
  meters: string | null
  material: string
  specification: string
  thickness: string
  cutting_length_mm: string
  raw_color: string
  spray_color: string
  pieces_per_bar: string | null
  raw_bar_length_m: string | null
  current_reported_minimum: string | null
  report_as_of?: string | null
  operations: TubeReportOperation[]
  basis_blockers: string[]
}
export interface TubeOrderAction {
  id: string
  kind: 'DISPATCH' | 'CANCEL'
  client_request_id: string
  confirmed_at: string
  actor_name: string
}
export interface TubeOrderDetail extends TubeOrderResult {
  sewing_group_id?: string | null
  sewing_products?: import('./sewingPlanOperations').SewingPlanMember[]
  group_records?: import('./sewingPlanOperations').SewingGroupRecord[]
  transferred_records?: Array<{
    id: string; order_number: string; actual_dispatch_date: string; actor_name: string
    sewing_plan_id: string; sewing_plan_number: string
    lines: Array<{ component_identity: string; part_name: string; unit: string; quantity: string
      source_factory_id: string; source_factory_name: string; factory_id: string; factory_name: string }>
  }>
  screen_print_pieces?: boolean
  internal_sewing_parts?: Array<ProcessingMaterialPair & {
    pieces?: SewingPlanPiece[]
    planned_amount?: string | null
    fabric_plan_part_key?: string | null; factory_id?: string
    component_identity: string; part_name: string; specification: string; unit: string
    expected_return_date?: string
    bom_quantity: string; quantity: number; unit_price: string; factory_name: string
  }>
  part_flow?: boolean; sewing_inputs?: boolean; fees_deferred?: boolean
  inputs?: TubePieceTarget[]
  plan_summary?: TubePlanSummary
  plan_options?: Pick<TubeOptions, 'source_kinds' | 'factories' | 'zones'> & { per_line_sources?: boolean }
  dispatch_records?: TubePlanDispatchRecord[]
  receipt_records?: TubePlanReceiptRecord[]
  record_correction?: TubePlanRecordCorrectionReceipt
  planned_materials?: Array<TubePlannedMaterialInput & Pick<TubeMaterialRow, 'name' | 'unit' | 'material_catalog_id' | 'material_selection_snapshot'> & Partial<Pick<TubeMaterialRow, 'specification' | 'material' | 'color'>> & { factory_name: string }>
  updated_at?: string
  planned_quantity?: string
  specification?: string
  material?: string
  materials?: TubeMaterialDetail[]
  source_label: string
  task_order_number: string
  task_number: string
  schedule_number: string
  product_number: string
  item_number: string
  product_name: string
  quantity: string
  unit: string
  color: string
  zone_id: string | null
  zone_name: string
  warehouse_name: string
  craft_name: string
  remark: string
  created_at: string
  created_by_name: string
  actual_dispatch_date: string | null
  dispatched_at: string | null
  dispatched_by_name: string
  cancelled_at: string | null
  cancelled_by_name: string
  cancel_remark: string
  permissions: { can_dispatch: boolean; can_cancel: boolean; can_receive?: boolean; can_correct_dispatch?: boolean; can_correct_receive?: boolean; can_edit_quantity?: boolean }
  lines: TubeDetailLine[]
  action?: TubeOrderAction
}
export interface TubeDispatchInput { client_request_id: string; actual_dispatch_date: string }
export interface TubePlanQuantityInput { lines: Array<{ order_line_id: string; quantity: string; unit_price?: string }> }
export interface TubeCancelInput { client_request_id: string; remark: string }
export interface TubePendingAction {
  order_id: string
  kind: 'DISPATCH' | 'CANCEL'
  etag: string
  payload: TubeDispatchInput | TubeCancelInput
}

export interface TubePlanSummary {
  planned_amount?: string | null
  bom_quantities?: Array<{ unit: string; quantity: string }>
  dispatch_required?: boolean
  receivable_quantity?: string
  received_amount?: string | null
  has_unknown_receipt_amount?: boolean
  quantity_totals?: Array<{ unit: string; bom_quantity: string; planned_quantity: string; dispatched_quantity: string; received_quantity: string; transferred_quantity?: string; receivable_quantity?: string }>
  bom_quantity: string
  planned_quantity: string
  dispatched_quantity: string | null
  received_quantity: string
  dispatch_progress: number | string | null
  input_totals?: Array<{ unit: string; dispatched_quantity: string }>
  receipt_progress: number | string | null
}
export interface TubePlanDispatchBatch {
  inputs?: Array<{ component_identity: string; quantity: string; print_order_line_id?: string }>
  source_kind: TubeSourceKind
  zone_id: string | null
  lines: Array<{ component_identity: string; quantity: string; factory_id: string; unit_price?: string }>
  materials?: TubeMaterialInput[]
  material_source_revision?: string
}
export type TubePlanDispatchInput = {
  client_request_id: string; actual_dispatch_date: string; remark: string
} & (TubePlanDispatchBatch & { batches?: never } | { batches: TubePlanDispatchBatch[]; inputs?: never; lines?: never })
export interface TubePlanReceiptInput {
  client_request_id: string
  receipt_date: string
  warehouse_id: string
  remark: string
  lines: Array<{ order_line_id: string; received_quantity: string; zone_id: string }>
}
export interface TubePlanDispatchRecord {
  id: string; client_request_id: string; order_number: string; actual_dispatch_date: string
  created_at: string; actor_name: string; source_kind: TubeSourceKind; zone_name: string; total_quantity: string
  lines: Array<{ component_identity: string; quantity: string; factory_id: string; factory_name: string; part_name?: string; unit?: string; price_unit?: OutsourcingPriceUnit; unit_area_sqm?: string | null; line_area_sqm?: string | null; unit_price?: string | null; planned_amount?: string | null; processor_source?: TubePieceSource['processor_source'] }>
  materials?: TubeMaterialDetail[]
}
export interface TubePlanReceiptRecord {
  quality_status?: OutsourcingQualityStatus
  received_amount?: string | null
  has_unknown_receipt_amount?: boolean
  id: string; client_request_id: string; receipt_number: string; receipt_date: string
  remark?: string
  created_at: string; actor_name: string; warehouse_id: string; warehouse_name: string; total_received_quantity: string
  lines: Array<ProcessingMaterialPair & { order_line_id: string; component_identity: string; received_quantity: string; zone_id: string; zone_name: string; unit?: string; part_name?: string; specification?: string; unit_price?: string | null; received_amount?: string | null }>
}
export interface TubePieceSource extends Partial<TubeSourceRow> {
  processor_source?: { factory_id: string; factory_name: string; order_id: string; order_number: string; order_line_id: string; available_quantity: string }
  screen_print_required?: boolean
  printed_available_quantity?: string
  component_identity: string; bom_line_id: string; parent_component_identity: string; parent_name: string
  part_name: string; specification: string; unit: string; pieces_per_part: number
  order_required: string; max_quantity: string; stock_quantity: string | null; blockers: string[]
}
export interface TubePieceTarget extends ProcessingMaterialPair {
  component_identity: string; bom_line_id: string; parent_component_identity: string; parent_name: string
  part_name: string; specification: string; unit: string; pieces_per_part: number
  target_quantity: string; dispatched_quantity: string; factory_id: string; factory_name: string
}
export type SewingPlanPiece = Omit<TubePieceTarget, 'dispatched_quantity'> & { dispatched_quantity: string | null }
export type TubePlanPendingAction = { order_id: string; etag: string } & (
  { kind: 'DISPATCH'; payload: TubePlanDispatchInput } | { kind: 'RECEIPT'; payload: TubePlanReceiptInput }
  | { kind: 'CORRECTION'; payload: TubePlanRecordCorrectionInput; request_conflict?: boolean }
)
export type TubePlanRecordCorrectionDraft = { record_kind: 'DISPATCH' | 'RECEIPT'; record_id: string } & (
  { operation: 'UPDATE'; business_date: string; lines: Array<{ component_identity: string; quantity: string }> }
  | { operation: 'DELETE' }
)
export type TubePlanRecordCorrectionInput = TubePlanRecordCorrectionDraft & { client_request_id: string }
export interface TubePlanRecordCorrectionReceipt {
  id: string; client_request_id: string; record_kind: 'DISPATCH' | 'RECEIPT'; record_id: string
  operation: 'UPDATE' | 'DELETE'; created_at: string
}
