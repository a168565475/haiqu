import type { ReportingScope } from './reporting'

export type PlanCategory = ReportingScope['plan_category']

export interface AssignmentProduct {
  schedule_product_id: string
  task_number: string
  product_name: string
  product_base_name: string
  product_specification: string
  product_color: string
  product_line_number?: number
  order_quantity: string
  order_unit: string
}

export interface AssignmentOperation extends AssignmentProduct {
  workshop_id: string
  work_item_id: string
  operation_name: string
  display_name: string
  required_quantity: string | null
  reported_quantity: string
  unit: string
  status: 'IN_PROGRESS' | 'COMPLETED' | 'UNAVAILABLE'
  status_display: string
}

export interface EmployeeAssignment extends AssignmentOperation {
  employee_quantity: string
  production_line: number | null
}

export interface AssignmentEmployee {
  id: string
  name: string
  workshop_id: string
  workshop_name: string
  etag: string
  can_manage: boolean
  assignments: EmployeeAssignment[]
}

export interface EmployeeAssignmentBoard {
  employees: AssignmentEmployee[]
  products: AssignmentProduct[]
  has_more_products: boolean
  operations: AssignmentOperation[]
}

type AssignmentKey = Pick<AssignmentOperation, 'schedule_product_id' | 'work_item_id'>

export interface EmployeeAssignmentChange {
  employee_id: string
  etag: string
  add: (AssignmentKey & { production_line?: number })[]
  remove: AssignmentKey[]
}

export interface EmployeeAssignmentsInput {
  category: PlanCategory
  changes: EmployeeAssignmentChange[]
}
