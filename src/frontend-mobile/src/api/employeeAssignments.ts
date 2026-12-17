import { isAxiosError } from 'axios'
import type { EmployeeAssignmentBoard, EmployeeAssignmentsInput, PlanCategory } from '@/types/employeeAssignments'
import { apiClient } from '@/utils/request'

const path = '/api/v1/workshop-reporting/employee-assignments/'
const categoriesPath = '/api/v1/production-schedule-items/categories/'

export async function fetchEmployeeAssignments(
  category: PlanCategory, params: { search?: string; schedule_product_id?: string } = {}, signal?: AbortSignal,
) {
  const { data } = await apiClient.get<{ data: EmployeeAssignmentBoard }>(path, { params: { category, by_task: true, ...params }, signal })
  return data.data
}

function permissionDenied(error: unknown) {
  return isAxiosError(error) && error.response?.status === 403 && error.response.data?.error?.code === 'PERMISSION_DENIED'
}

export async function fetchEmployeeAssignmentBoards(signal?: AbortSignal) {
  let categories: PlanCategory[]
  try {
    const { data } = await apiClient.get<{ data: PlanCategory[] }>(categoriesPath, { signal })
    categories = data.data
  } catch (error) {
    if (!permissionDenied(error)) throw error
    // 仅拥有“查看全部排产”的岗位可读派工接口，类别列表却要求普通排产查看权限。
    categories = ['METAL', 'CUTTING', 'SEWING', 'ASSEMBLY']
  }
  const results = await Promise.allSettled(categories.map(category => fetchEmployeeAssignments(category, {}, signal)))
  const boards: Partial<Record<PlanCategory, EmployeeAssignmentBoard>> = {}
  for (const [index, result] of results.entries()) {
    if (result.status === 'fulfilled') boards[categories[index]] = result.value
    else if (!permissionDenied(result.reason)) throw result.reason
  }
  if (results.length && !Object.keys(boards).length && results[0].status === 'rejected') throw results[0].reason
  return boards
}

export async function saveEmployeeAssignments(payload: EmployeeAssignmentsInput) {
  const versions = payload.changes.map(change => change.etag).join(', ')
  await apiClient.put(path, payload, { headers: { 'If-Match': versions } })
}
