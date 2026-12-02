import { apiClient } from '@/utils/request'

export interface AttendanceLocation {
  name: string
  detail: string
  latitude: number
  longitude: number
  radius_m: number
}

export interface PunchStatus {
  employee_name: string
  can_repeat: boolean
  date: string
  rule_name: string
  locations: AttendanceLocation[]
  records: Array<{ kind: string; time: string; location: string; exception: string; erp_shift?: PunchShift }>
  blocked_reason: string
  etag: string
}

export interface PunchReceipt { time: string; location: string }
export interface Coordinates { latitude: number; longitude: number }
export type PunchShift = 'morning' | 'evening'
export interface PunchAssignment {
  assignment_id: string
  task_number: string
  product_name: string
  product_base_name: string
  product_color?: string
  product_line_number?: number
  operation_name: string
  display_name: string
  unit: string
  required_quantity: string
  completed_quantity: string
  production_line: number | null
}
export interface PunchReportLine { assignment_id: string; quantity: number }

const path = '/api/v1/attendance/punch/'

export async function getPunchStatus() {
  return (await apiClient.get<{ data: PunchStatus }>(path)).data.data
}

export async function getPunchAssignments(): Promise<PunchAssignment[]> {
  const { data } = await apiClient.get<{ data: { assignments: PunchAssignment[] } }>('/api/v1/workshop-reporting/my-punch-assignments/')
  const rows = data.data?.assignments
  if (!Array.isArray(rows) || rows.some(row => !row.assignment_id || !row.unit || !row.task_number
    || !row.product_base_name || !row.product_name || !row.operation_name || !/^\d+(\.\d+)?$/.test(row.required_quantity) || !/^\d+(\.\d+)?$/.test(row.completed_quantity))) {
    throw new Error('派工清单不完整，请重新读取。')
  }
  return rows
}

export async function submitPunch(position: Coordinates, etag: string, shift: PunchShift, reportLines?: PunchReportLine[]) {
  return (await apiClient.post<{ data: PunchReceipt }>(path, { ...position, shift, ...(reportLines ? { report_lines: reportLines } : {}) }, {
    headers: { 'If-Match': etag },
  })).data.data
}
