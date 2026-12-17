import { apiClient } from './request'
import type { EmployeeAssignmentBoard, EmployeeAssignmentsInput } from '@/types/employeeAssignments'
import type { PlanCategory } from '@/types/productionScheduling'
import type { DataResponse } from '@/types/referenceData'

const path = '/api/v1/workshop-reporting/employee-assignments/'

export async function fetchEmployeeAssignments(category: PlanCategory, options: { search?: string; schedule_product_id?: string } = {}) {
  const { data } = await apiClient.get<DataResponse<EmployeeAssignmentBoard>>(path, { params: { category, by_task: true, ...options } })
  return data.data
}

export async function saveEmployeeAssignments(payload: EmployeeAssignmentsInput) {
  const etags = payload.changes.map(change => change.etag)
  await apiClient.put(path, payload, { headers: { 'If-Match': etags.join(', ') } })
}
