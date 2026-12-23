import type { PageMeta } from './referenceData'

export type EditableResourceKind = 'employees' | 'crafts' | 'operations'
export type ResourceKind = 'workshops' | EditableResourceKind
export type RecordStatus = 'ACTIVE' | 'INACTIVE'
export type WorkshopEmployeeStatus = 'ACTIVE' | 'LEFT'
export type CraftType = 'INTERNAL' | 'EXTERNAL'
export type PlanCategory = 'METAL' | 'CUTTING' | 'SEWING' | 'ASSEMBLY'
export type OutsourcingCode = 'POWDER_COATING' | 'EMBROIDERY' | 'SCREEN_PRINTING' | 'CUTTING' | 'SEWING'

export interface Workshop {
  id: string
  name: string
  status: RecordStatus
  status_display: string
  employee_count: number
  active_employee_count: number
  active_supervisor_count: number
  craft_count: number
  active_craft_count: number
  operation_count: number
  created_at: string
  updated_at: string
}

export interface WorkshopEmployee {
  id: string
  workshop: string | null
  workshop_name: string
  position: string
  name: string
  employee: string | null
  employee_code: string | null
  employee_name: string | null
  employee_status: string | null
  employee_archived: boolean
  department: string
  roles: string
  is_supervisor: boolean
  status: WorkshopEmployeeStatus
  status_display: string
  can_edit: boolean
  role_workshop: string | null
  role_workshop_name: string | null
  /** 主任手工添加、不用企业微信的人 */
  is_local?: boolean
  /** 已从本车间名单移除 */
  roster_hidden?: boolean
  created_at: string
  updated_at: string
}

export type WorkshopOption = Pick<Workshop, 'id' | 'name' | 'status'>

export interface WorkshopEmployeeOptions {
  workshops: WorkshopOption[]
  editable_workshops: WorkshopOption[]
}

export interface Craft {
  id: string
  craft_type: CraftType
  craft_type_display: string
  plan_category: PlanCategory | null
  plan_category_display: string | null
  outsourcing_code: OutsourcingCode | null
  outsourcing_code_display: string | null
  workshop: string | null
  workshop_name: string | null
  name: string
  status: RecordStatus
  status_display: string
  operation_count: number
  active_operation_count: number
  created_at: string
  updated_at: string
}

export interface Operation {
  id: string
  operation_number: string
  product_name: string
  craft: string
  craft_name: string
  craft_type: CraftType
  craft_type_display: string
  workshop: string | null
  workshop_name: string | null
  name: string
  reporting_unit: string | null
  reporting_unit_name: string | null
  status: RecordStatus
  status_display: string
  created_at: string
  updated_at: string
}

export type WorkshopConfigRecord = Workshop | WorkshopEmployee | Craft | Operation

export interface WorkshopEmployeeInput {
  workshop: string
  position: string
  is_supervisor: boolean
  status: WorkshopEmployeeStatus
}

export interface CraftInput {
  craft_type: CraftType
  plan_category: PlanCategory | null
  outsourcing_code: OutsourcingCode | null
  workshop: string | null
  name: string
  status: RecordStatus
}

export interface OperationInput {
  product_name: string
  craft: string
  name: string
  reporting_unit?: string | null
  status: RecordStatus
}

export type WorkshopConfigInput = WorkshopEmployeeInput | CraftInput | OperationInput

export interface PaginatedWorkshopConfig<T extends WorkshopConfigRecord> {
  data: T[]
  meta: PageMeta
}

export interface VersionedWorkshopConfig<T extends WorkshopConfigRecord> {
  data: T
  etag: string
}

export type WorkshopConfigQuery = Record<string, string | number | boolean | undefined>
export type WorkshopConfigSummary = Record<string, number>
