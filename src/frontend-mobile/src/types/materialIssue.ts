export const taskIssueLabels = {
  TASK_PACKAGING: '整单包材', TASK_METAL: '整单管材', TASK_CUTTING: '裁剪整单领料',
  TASK_SEWING: '车缝整单领料', TASK_ASSEMBLY: '装配整单领料',
} as const
export type TaskIssueScope = keyof typeof taskIssueLabels
export function isTaskIssueScope(value: unknown): value is TaskIssueScope {
  return typeof value === 'string' && Object.prototype.hasOwnProperty.call(taskIssueLabels, value)
}
export type MaterialIssueStatus = 'DRAFT' | 'PENDING_REVIEW' | 'RETURNED' | 'ISSUED'
export type MaterialIssueStockMode = 'LEGACY' | 'PUBLIC_V2'
export type MaterialIssueSourceKind = 'STOCK' | 'CUTTING_DIRECT'
export interface NamedOption { id: string; name: string }
export interface MaterialIssueProduct {
  id: string; product_number: string; product_name: string; specification: string
  specification_display?: string; color: string; quantity?: string; unit?: string
}
export interface MaterialIssueOptions {
  production_tasks: { id: string; task_number: string; order_number: string }[]
  workshops: NamedOption[]
  recipients: (NamedOption & { workshop_id: string })[]
}
export interface MaterialAttribute { key: string; label: string; value: string }
export interface MaterialRequirement {
  product_color_option?: { id: string; label: string }
  product_color_options?: { id: string; label: string; quantity_per_set: string | null }[]
  requirement_id: string; stock_item_id: string; stock_mode?: MaterialIssueStockMode
  line_type: 'RAW' | 'SEMI'; section_code: string; material_number: string; material_name: string
  specification: string; color: string; material?: string; unit: string; part_names?: string[]
  component_kind?: '' | 'CUT_PIECE' | 'SEWN_PART'; parent_part_id?: string | null; parent_part_name?: string
  direct_available_quantity?: string; source_kind?: MaterialIssueSourceKind
  required_quantity: string; internal_issued_quantity: string; outsourcing_issued_quantity: string
  quantity_per_set?: string | null; packaging_sets_per_unit?: string[]
  pending_issue_quantity?: string; order_remaining: string; available_stock: string; max_issue_quantity: string
  product_order_remaining?: string | null; component_order_remaining?: string
  validation_errors: string[]; warehouse_zones?: string[]; warehouse_zone?: string; completed_craft?: string
  processing_status?: string; bom_attributes?: MaterialAttribute[]
  material_selection_snapshot?: {
    schema_version?: number; name?: string; unit_name?: string; template_key?: string
    attributes?: Record<string, string>; color_card?: string; color_code?: string
  }
  conversion_snapshot?: {
    kind: string; pieces_per_bar?: number; raw_bar_length_m?: string; part_name?: string
    integer_required?: boolean; physical_issued_quantity?: string
    component_identity?: string; public_bom_snapshot?: { line?: { part_name?: string } }
    public_identity?: { identity_key: string; identity_snapshot?: { semi_kind?: string } }
  }
  semi_balance_allocations?: { balance_id: string; max_issue_quantity: string }[]
}
type MaterialIssueQuantityField = 'required_quantity' | 'internal_issued_quantity' | 'outsourcing_issued_quantity'
  | 'order_remaining' | 'available_stock' | 'max_issue_quantity'

export type MaterialIssueLine = Omit<MaterialRequirement, 'stock_item_id' | 'validation_errors' | MaterialIssueQuantityField>
  & Record<MaterialIssueQuantityField, string | null> & {
  assembly_product_label?: string
  id: string; requested_quantity: string; issued_quantity: string | null
  returned_quantity?: string; net_issued_quantity?: string
  bar_count?: string; meters?: string
  public_stock_allocations?: {
    id: string; warehouse_zone: string; stock_quantity: string; stock_unit: string; meter_quantity: string | null
  }[]
}
export interface AssemblySetCounts {
  pipe: number | null
  sewing: { product_line_id: string; count: number; label?: string }[]
}
export interface MaterialIssue {
  assembly_set_counts?: AssemblySetCounts
  issue_scope?: 'PRODUCT' | TaskIssueScope
  assembly_products?: { issue_id: string; product_line_id: string; schedule_product_id: string; label: string; sets: number }[]
  assembly_root_id?: string
  assembly_tubes?: { stock_item_id: string; name: string; specification: string; color: string;
    requested_quantity: number; issued_quantity: number; returned_quantity: number }[]
  id: string; issue_number: string; status: MaterialIssueStatus; status_display: string; version: number
  stock_mode?: MaterialIssueStockMode
  plan_category?: string | null; reference_set_count?: number | null
  stock_quantities_unavailable?: boolean
  production_task: { id: string; task_number: string; order_number: string } | null
  product: MaterialIssueProduct | null; workshop: NamedOption | null
  recipient: { id: string | null; name: string } | null; created_by: NamedOption
  issue_at: string | null; remark: string; line_count: number; lines: MaterialIssueLine[]
  submitted_at: string | null; issued_at: string | null; created_at: string; updated_at: string
  audit_events: { id: string; action: string; action_display: string; reason: string; created_at: string; actor: NamedOption }[]
}
export interface MaterialRequirementResponse {
  products?: MaterialIssueProduct[]
  source_revision_hash: string; items: MaterialRequirement[]
  blockers: { code: string; detail?: string; section_code?: string | null; excluded_from_issue?: boolean }[]
}
export interface IssueWriteLine { requirement_id: string; requested_quantity: string; source_kind?: MaterialIssueSourceKind }
export interface IssueWritePayload {
  assembly_set_counts?: AssemblySetCounts
  issue_scope?: TaskIssueScope
  production_task_id: string; product_line_id?: string; workshop_id: string
  recipient_workshop_employee_id: string; issue_at: string; remark: string; lines: IssueWriteLine[]
  schedule_product_id?: string; plan_category?: string; client_request_id?: string
  reference_set_count?: number | null
}
export interface VersionedIssue { data: MaterialIssue; etag: string }
export interface MaterialIssuePage {
  data: MaterialIssue[]; meta: { page: number; page_size: number; total: number; total_pages: number }
}
