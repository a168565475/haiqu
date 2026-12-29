import type { PageMeta } from './referenceData'

export type WageSchemeStatus = 'DRAFT' | 'PENDING_APPROVAL' | 'PENDING_FINAL' | 'APPROVED' | 'RETURNED' | 'SUPERSEDED'
export type WageSchemeLineStatus = 'ACTIVE' | 'VOID'
export type WorkCountingMode = 'ORDER' | 'SET' | 'PIECE' | 'GROUP'

export interface ReportingOption { id: string; name: string; workshop_id?: string; plan_category?: string | null }
/** 一个部位用在哪些款色上，各多少 */
export interface PartVariant {
  label: string
  products: { id: string; color: string; material: string; quantity: number; unit: string }[]
}
export interface BomDisplayOption {
  id: string
  component_identity: string
  name: string
  material: string
  specification: string
  label: string
  task_quantities?: Record<string, number>
  cutting_choice?: { label: string; ids: string[] }
  display_label?: string
  variants?: PartVariant[]
  source_type: 'METAL' | 'CUTTING'
  component_kind: '' | 'CUT_PIECE' | 'SEWN_PART'
  pieces_per_product: number | null
  parts_per_product: number | null
  internal_sewing_quantity?: number
  pieces_per_part: number | null
  unit: string
  cutting_sets_per_product: number | null
  cutting_pieces_per_set: number | null
}
export interface OperationOption extends ReportingOption {
  operation_number: string
  product_name: string
  craft_id: string
  unit_id: string | null
  unit_name: string | null
  unit_price?: string | null
  times_per_product?: number | null
}
export interface ReportingContext {
  task_member_ids?: string[]
  task_quantity?: number
  task_members?: { color: string; name: string; quantity: number; unit: string }[]
  schedule_product: null | ReportingScheduleProduct
  schedule_products: ReportingScheduleProduct[]
  workshops: ReportingOption[]
  crafts: ReportingOption[]
  operations: OperationOption[]
  bom_items: BomDisplayOption[]
  employees: ReportingOption[]
}
export interface ReportingScheduleProduct {
    id: string; product_line_id: string; production_task_id: string; task_number: string; order_number: string
    product_name: string; product_number: string; product_code?: string; product_specification: string; product_color: string
    planned_quantity: string; order_quantity: string; unit_name: string
}
export interface PlanWageStatus {
  progress_scope?: 'TASK' | 'PRODUCT'
  schedule_product_id: string
  workshop_id: string | null
  craft_id: string | null
  status: WageSchemeStatus | 'NOT_CREATED' | 'NO_EFFECTIVE_VERSION' | 'UNAVAILABLE' | 'FORBIDDEN' | 'CONFLICT'
  scheme_id: string | null
  can_report: boolean
  reason: string
  estimated_wage: string | null
  progress_percent: number | null
  plan_status: 'IN_PROGRESS' | 'COMPLETED'
  plan_status_display: string
}
export interface ScheduleProgressValue {
  status: 'READY' | 'NOT_CONFIGURED' | 'NOT_APPLICABLE'
  percentage: number | null
  display: string
}
export interface ScheduleProgressStatus {
  schedule_id: string
  progress: Record<'MATERIAL' | 'METAL' | 'SEWING' | 'ASSEMBLY', ScheduleProgressValue>
  as_of_date?: string
  overall_percentage?: number | null
  stage_progress?: Record<ScheduleStageKey, ScheduleStageProgress>
  outbound_progress?: ScheduleStageProgress
  outsourcing_status?: Record<'METAL' | 'SEWING', ScheduleOutsourcingStatus>
}

export type ScheduleOutsourcingState = 'NONE' | 'WAITING' | 'IN_PROGRESS' | 'RETURNED' | 'SHORTAGE' | 'UNKNOWN'
export type ScheduleOutsourcingRisk = 'none' | 'normal' | 'attention' | 'slow' | 'urgent' | 'unknown'
export interface ScheduleOutsourcingRecord {
  is_plan?: boolean
  progress_percent?: number | null
  bom_quantity?: string | null
  received_quantity?: string | null
  transferred_quantity?: string | null
  covered_quantity?: string | null
  id: string
  order_number: string
  craft_name: string
  factory_name: string
  quantity_unit: string
  expected_return_date: string | null
  remaining_quantity: string | null
  remaining_display: string
  state: ScheduleOutsourcingState
  risk: ScheduleOutsourcingRisk
  description: string
}
export interface ScheduleOutsourcingStatus {
  is_plan?: boolean
  progress_percent?: number | null
  bom_quantity?: string | null
  received_quantity?: string | null
  transferred_quantity?: string | null
  covered_quantity?: string | null
  state: ScheduleOutsourcingState
  risk: ScheduleOutsourcingRisk
  description: string
  records: ScheduleOutsourcingRecord[]
}

export type ScheduleStageKey = 'METAL' | 'CUTTING' | 'SEWING' | 'ASSEMBLY'
export interface ScheduleProductStageProgress {
  received_quantity?: number | null
  order_quantity?: number | null
  outbound_quantity?: number | null
  schedule_product_id: string
  status: ScheduleProgressValue['status']
  percentage: number | null
  planned_date: string | null
}
export interface ScheduleStageProgress {
  status: ScheduleProgressValue['status']
  percentage: number | null
  products: ScheduleProductStageProgress[]
}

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

export interface WageSchemeLine {
  source_products?: { color: string; material: string; quantity: number | null; unit: string }[]
  source_colors?: string[]
  id: string
  line_number: number
  work_item_id: string
  craft_id: string
  operation_id: string
  display_name: string
  display_label?: string
  /** 管材的切割长度；查不到唯一长度时为空 */
  cutting_length_mm?: number | null
  craft_name: string
  operation_name: string
  operation_number: string
  bom_component_identity: string | null
  cutting_components?: CuttingGroupComponent[]
  cutting_summary?: CuttingDisplayPart[]
  counting_mode: WorkCountingMode
  counting_mode_display: string
  order_quantity: string | number | null
  required_quantity: string | null
  completed_quantity?: string | null
  completed_amount?: string | null
  estimated_amount?: string | null
  production_description: string
  unit_name: string
  previous_price: string | null
  revised_price: string | null
  declared_price: string
  /** 单价 × 每件做几次 = declared_price */
  unit_price?: string
  times_per_product?: number
  cumulative_quantity?: string
  production_date_quantity?: string
  last_workshop_employee_id?: string | null
  last_employees?: WorkReportEmployee[]
  assigned_employees?: WorkReportEmployee[]
  status: WageSchemeLineStatus
  note: string
}

export interface WageScheme {
  task_member_ids?: string[]
  id: string
  scheme_number: string
  status: WageSchemeStatus
  status_display: string
  version: number
  revision: number
  can_create_change: boolean
  can_withdraw?: boolean
  /** 现在轮到当前这个人批 */
  can_decide?: boolean
  withdrawn_by_me?: boolean
  pending_change_id?: string | null
  parent_scheme: null | { id: string; scheme_number: string; version: number; effective_from: string; effective_to: string | null }
  product_line_id: string
  schedule_product_id: string | null
  production_task: { id: string; task_number: string; order_number: string }
  product: { name: string; number: string; code?: string; specification: string }
  workshop: ReportingOption
  scope_craft: ReportingOption
  crafts: ReportingOption[]
  operation_product_name: string
  effective_from: string | null
  effective_to: string | null
  remark: string
  line_count: number
  declared_total: string
  estimated_total?: string | null
  lines: WageSchemeLine[]
  events: Array<{ id: string; action: string; action_display: string; scheme_revision: number; actor: string; comment: string; created_at: string }>
  approved_by: string | null
  approved_at: string | null
  created_by_id: string
  created_by: string
  created_at: string
  updated_at: string
}

export interface WageSchemeLineInput {
  work_item_id?: string
  bom_line_id?: string | null
  bom_line_ids?: string[]
  craft_id: string
  operation_id: string
  display_name: string
  counting_mode: WorkCountingMode
  production_description: string
  previous_price: string | null
  revised_price: string | null
  declared_price: string
  unit_price?: string
  times_per_product?: number
  status: WageSchemeLineStatus
  note: string
}
export interface WageSchemeInput {
  task_scope?: boolean
  task_member_ids?: string[]
  product_line_id: string
  workshop_id: string
  schedule_product_id: string | null
  craft_ids: string[]
  operation_product_name?: string
  remark: string
  history_source_scheme_id?: string | null
  lines: WageSchemeLineInput[]
}

export interface WorkReportLine {
  id: string; line_number: number; scheme_line_id: string; work_item_id: string
  workshop_employee_id: string; employee_name: string; production_line: number | null
  display_name: string; craft_name: string; operation_name: string; unit_name: string
  cutting_length_mm?: number | null
  quantity: string; order_quantity_snapshot: number
  cumulative_quantity: string | null; required_quantity: string | null
  unit_price: string; amount: string
}
export interface WorkReport {
  can_delete?: boolean; etag?: string
  id: string; report_number: string; production_date: string
  production_task: { id: string; task_number: string; order_number: string }
  product: { name: string; number: string; code?: string }
  product_line_id: string; schedule_product_id: string; workshop: ReportingOption
  scope_craft: ReportingOption
  scheme_id: string; scheme_version: number; revision: number; recorder: string; total_amount: string
  completed_plan: boolean
  updated_by: string; line_count: number; lines: WorkReportLine[]; created_at: string; updated_at: string
}
export interface WorkReportDay {
  production_date: string; report_count: number; order_count: number; product_count: number
  employee_count: number; line_count: number; total_amount: string; last_saved_at: string
}
export type WorkReportPlanCategory = 'CUTTING' | 'SEWING'
export interface WorkReportTaskOption {
  id: string
  task_number: string
}
export interface WorkReportProductOption {
  id: string
  production_task_id: string
  task_number: string
  code: string
  name: string
  number: string
}
export interface WorkReportFilters {
  production_task_ids?: string[]
  product_line_ids?: string[]
  production_task_id?: string
  schedule_product_id?: string
  workshop_id?: string
  craft_id?: string
  plan_category?: WorkReportPlanCategory
}

export interface Paginated<T> { data: T[]; meta: PageMeta }
export interface Versioned<T> { data: T; etag: string }
export interface WorkReportEmployee { workshop_employee_id: string; production_line: number | null }

export interface PendingWorkReport {
  id: string
  etag: string
  work_date: string
  employee_name: string
  workshop_name: string
  task_number: string
  product_name: string
  operation_name: string
  display_name: string
  quantity: number
  /** 主管核实前改过的才有：员工原来报的 */
  reported_quantity: number | null
  adjusted_by_name: string | null
  unit: string
  production_line: number | null
  status: 'PENDING' | 'CONFIRMED'
  can_confirm: boolean
  report_id: string | null
}
/** 改完一条的回话：还超出剩余可报时带一句提示 */
export type AdjustedWorkReport = PendingWorkReport & { notice: string }
export interface PendingWorkReportOrder {
  task_id: string
  task_number: string
  work_date: string
  status: PendingWorkReport['status']
  etag: string
  can_confirm: boolean
  employee_count: number
  row_count: number
  reports: { id: string; report_number: string }[]
  rows: (PendingWorkReport & {
    employee_id: string
    report_number: string | null
    product_base_name: string
    product_specification: string
    product_color: string
  })[]
}
