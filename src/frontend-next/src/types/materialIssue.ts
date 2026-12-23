import type { BomAttributeField } from './bomAttributes'

export type MaterialIssueStatus = 'DRAFT' | 'PENDING_REVIEW' | 'RETURNED' | 'ISSUED'
export type MaterialIssueLineType = 'RAW' | 'SEMI'
export type SewingSetInputs = Record<MaterialIssueLineType, Record<string, string>>
export interface SewingSetCount { product_line_id: string; count: number | null; label?: string }
export type MaterialIssueStockMode = 'LEGACY' | 'PUBLIC_V2'
export const taskIssueLabels = {
  TASK_PACKAGING: '整单包材', TASK_METAL: '整单管材', TASK_CUTTING: '裁剪整单领料',
  TASK_SEWING: '车缝整单领料', TASK_ASSEMBLY: '装配整单领料',
} as const
export type TaskIssueScope = keyof typeof taskIssueLabels
export function isTaskIssueScope(value: unknown): value is TaskIssueScope {
  return typeof value === 'string' && Object.prototype.hasOwnProperty.call(taskIssueLabels, value)
}

export interface NamedOption { id: string; name: string }
export interface MaterialIssueTaskOption {
  id: string; task_number: string; order_number: string; customer_name: string; status: string
}
export interface DirectIssueChoice {
  plan_category: 'METAL' | 'CUTTING' | 'SEWING' | 'ASSEMBLY'
  issue_scope: 'PRODUCT' | Exclude<TaskIssueScope, 'TASK_PACKAGING'>
  workshop_id: string
  product_line_id?: string
  schedule_product_id?: string
}
export interface DirectIssueTask extends Pick<MaterialIssueTaskOption, 'id' | 'task_number' | 'order_number'> {
  choices: DirectIssueChoice[]
}
export interface MaterialIssueOptions {
  production_tasks: MaterialIssueTaskOption[]
  workshops: NamedOption[]
  recipients: (NamedOption & { workshop_id: string })[]
}
export interface MaterialIssueProduct {
  id: string; line_number?: number; product_number: string; product_name: string
  specification: string; color: string; quantity?: string; unit?: string; image_file_id: string | null
  specification_display?: string; material?: string
}
export interface MaterialRequirement {
  product_color_option?: { id: string; label: string }
  product_color_options?: { id: string; label: string; quantity_per_set: string | null }[]
  quantity_per_set?: string | null
  packaging_sets_per_unit?: string[]
  component_kind?: '' | 'CUT_PIECE' | 'SEWN_PART'
  parent_part_id?: string | null
  parent_part_name?: string
  source_kind?: 'STOCK' | 'CUTTING_DIRECT'
  direct_available_quantity?: string
  material_catalog_id?: string | null
  material_selection_snapshot?: import('./materialCatalog').MaterialSelectionSnapshot | Record<string, never>
  bom_attributes?: BomAttributeField[]
  stock_mode?: MaterialIssueStockMode
  stock_before?: string | null
  stock_after?: string | null
  public_stock_allocations?: MaterialIssuePublicAllocation[]
  conversion_snapshot?: {
    source_kind?: 'STOCK' | 'CUTTING_DIRECT'
    kind: string; part_name?: string; pieces_per_bar?: number; raw_bar_length_m?: string; cutting_length_mm?: number | string
    whole_bar_required?: boolean; integer_required?: boolean; issued_pieces?: number | string
    raw_deducted_bar_count?: string; raw_deducted_meters?: string
    component_identity?: string
    public_identity?: { identity_key: string; identity_snapshot?: { semi_kind?: string; completed_craft?: { code?: string } } }
    public_bom_snapshot?: { line?: { part_name?: string } }
    physical_issued_quantity?: string
    manufacturing_issued_pieces?: string | null
  }
  semi_balance_allocations?: Array<{ balance_id: string; available_stock: string; pending_issue_quantity?: string; max_issue_quantity: string }>
  batch_candidates?: MaterialIssueBatch[]
  batch_allocations?: MaterialIssueBatch[]
  bar_count?: string; meters?: string
  requirement_id: string; stock_item_id: string; line_type: MaterialIssueLineType; section_code: string
  material_number: string; material_name: string; material?: string; part_names?: string[]; specification: string; color: string; unit: string
  required_quantity: string; internal_issued_quantity: string; outsourcing_issued_quantity: string
  pending_issue_quantity?: string
  product_order_remaining?: string | null
  order_remaining: string; available_stock: string; max_issue_quantity: string; bom_version: number
  warehouse_zones?: string[]
  validation_errors: string[]
  completed_craft?: string; processing_status?: string; warehouse_zone?: string; quality?: 'AVAILABLE' | 'DEFECTIVE'
  component_required_quantity?: string; component_internal_issued_quantity?: string
  component_pending_issue_quantity?: string; component_order_remaining?: string
}
export interface MaterialIssuePublicAllocation {
  id: string; balance_id: string; warehouse_zone: string
  requested_quantity: string; stock_quantity: string; stock_unit: string
  meter_quantity: string | null
  before_quantity: string; after_quantity: string
  before_meter_quantity: string | null; after_meter_quantity: string | null
}
export interface MaterialIssueBatch {
  inbound_line_id: string; inbound_number?: string; warehouse_name?: string; zone_name?: string
  raw_bar_length_m?: string; available_quantity?: string; available_meters?: string
  requested_pieces?: string; bar_count?: string; meters?: string; after_bar_count?: string; after_meters?: string
}
type MaterialIssueQuantityField = 'required_quantity' | 'internal_issued_quantity' | 'outsourcing_issued_quantity'
  | 'order_remaining' | 'available_stock' | 'max_issue_quantity'

export type MaterialIssueLine = Omit<MaterialRequirement,
  'requirement_id' | 'stock_item_id' | 'bom_version' | 'validation_errors' | MaterialIssueQuantityField
> & Record<MaterialIssueQuantityField, string | null> & {
  assembly_product_label?: string
  id: string; line_number: number; requirement_id: string; raw_material_id: string | null
  semi_finished_balance_id?: string
  requested_quantity: string; issued_quantity: string | null
  returned_quantity?: string; net_issued_quantity?: string
}
export interface MaterialIssueEvent {
  id: string; action: string; action_display: string; issue_version: number
  actor: NamedOption; reason: string; created_at: string
}
export interface AssemblySetCounts {
  pipe: number | null
  sewing: { product_line_id: string; count: number; label?: string }[]
}
export interface MaterialIssue {
  sewing_set_counts?: SewingSetCount[]
  sewing_piece_set_counts?: SewingSetCount[]
  is_warehouse_direct?: boolean
  product_summary?: { product_name: string; specification: string; color: string; material: string }[]
  assembly_set_counts?: AssemblySetCounts
  issue_scope?: 'PRODUCT' | TaskIssueScope
  assembly_products?: { issue_id: string; product_line_id: string; schedule_product_id: string; label: string; sets: number }[]
  assembly_root_id?: string
  assembly_tubes?: { stock_item_id: string; name: string; specification: string; color: string;
    requested_quantity: number; issued_quantity: number; returned_quantity: number }[]
  plan_category?: string | null
  reference_set_count?: number | null
  stock_mode?: MaterialIssueStockMode
  stock_quantities_unavailable?: boolean
  id: string; issue_number: string; status: MaterialIssueStatus; status_display: string; version: number
  production_task: (MaterialIssueTaskOption & { customer_name: string }) | null
  product: MaterialIssueProduct | null; workshop: NamedOption | null; recipient: { id: string | null; name: string } | null
  issue_at: string | null; remark: string; source_revision_hash: string; line_count: number
  lines: MaterialIssueLine[]; audit_events: MaterialIssueEvent[]
  created_by: NamedOption; submitted_at: string | null; issued_at: string | null; issued_by: NamedOption | null
  created_at: string; updated_at: string
}
export interface MaterialIssuePreviewLine extends Partial<MaterialIssueLine> {
  line_id?: string
}
export interface MaterialIssuePreview {
  can_confirm: boolean
  lines: MaterialIssuePreviewLine[]
  errors?: { code: string; detail: string }[]
}
export interface PaginatedMaterialIssues {
  data: MaterialIssue[]
  meta: { page: number; page_size: number; total: number; total_pages: number }
}
export interface MaterialRequirementBlocker {
  code: string
  detail?: string
  section_code?: string | null
  excluded_from_issue?: boolean
}
export interface MaterialRequirementResponse {
  source_revision_hash: string; items: MaterialRequirement[]; blockers: MaterialRequirementBlocker[]
  products?: MaterialIssueProduct[]
}
