export type WageSchemeStatus = 'DRAFT' | 'PENDING_APPROVAL' | 'APPROVED' | 'RETURNED' | 'SUPERSEDED'
type WageCountingMode = 'ORDER' | 'PIECE' | 'SET' | 'GROUP'

export interface CuttingGroupComponent {
  component_identity: string
  name: string
  source_label?: string
  quantity_per_group: number
  unit: string
}
export type CuttingDisplayPart = CuttingGroupComponent | {
  component_identity: string; name: string; source_label?: string; quantity_text: string
}

export interface WageSchemeSummary {
  id: string
  number: string
  status: WageSchemeStatus
  status_display: string
  can_edit: boolean
  can_change: boolean
  is_change: boolean
}

export interface WageTarget {
  schedule_product_id: string
  product_line_id: string
  task_number: string
  schedule_date: string
  product_name: string
  product_number: string
  product_specification: string
  product_color: string
  workshop_id: string
  workshop_name: string
  craft_id: string
  craft_name: string
  scheme: WageSchemeSummary | null
}

export interface WageTargetResponse {
  data: WageTarget[]
  meta?: { page: number; total_pages: number }
}

export interface WageBomOption {
  task_quantities?: Record<string, number>
  cutting_choice?: { label: string; ids: string[] }
  id: string
  identity: string
  name: string
  required_quantity: string | null
  problem: string
}

export interface WageOperation {
  id: string
  name: string
  product_name: string
  unit: string
}

export interface WageFormOptions {
  task_member_ids?: string[]
  target: WageTarget
  plan_category?: string
  order_quantity: string
  bom_options: WageBomOption[] | null
  requires_product_name: boolean
  operations: WageOperation[]
}

export interface WageLineInput {
  work_item_id?: string
  counting_mode?: WageCountingMode
  craft_id: string
  operation_id: string
  bom_line_id: string | null
  bom_line_ids?: string[]
  display_name: string
  declared_price: string
  previous_price: string | null
  revised_price: string | null
  production_description: string
  status: 'ACTIVE' | 'VOID'
  note: string
}

export interface WageSchemeInput {
  task_scope?: boolean
  task_member_ids?: string[]
  schedule_product_id: string
  product_line_id: string
  workshop_id: string
  craft_ids: string[]
  operation_product_name?: string
  remark: string
  lines: WageLineInput[]
}

export type SavedWageLine = Omit<WageLineInput, 'bom_line_id' | 'work_item_id' | 'counting_mode'> & {
  work_item_id: string
  counting_mode: WageCountingMode
  operation_name: string
  order_quantity?: number | null
  source_products?: { color: string; quantity: number | null; unit: string }[]
  bom_component_identity: string | null
  cutting_components?: CuttingGroupComponent[]
  cutting_summary?: CuttingDisplayPart[]
}

export interface SavedWageScheme {
  id: string
  task_member_ids?: string[]
  scheme_number: string
  status: WageSchemeStatus
  status_display: string
  can_create_change: boolean
  can_withdraw?: boolean
  parent_scheme: { id: string } | null
  operation_product_name: string
  remark: string
  lines: SavedWageLine[]
}

export type WageSubmission = Pick<SavedWageScheme, 'id' | 'scheme_number' | 'status' | 'status_display' | 'can_withdraw'> & {
  change_target: WageTarget | null
  production_task: { task_number: string }
  product: { name: string }
  workshop: { name: string }
  scope_craft: { id?: string; name: string }
  schedule_product_id?: string | null
}

export interface VersionedWageScheme {
  data: SavedWageScheme
  etag: string
}
