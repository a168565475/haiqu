import { apiClient } from '@/utils/request'

export interface PendingWorkReportLine {
  id: string
  employee_name: string
  product_name: string
  product_base_name: string
  product_specification: string
  product_color: string
  operation_name: string
  display_name: string
  unit: string
  quantity: number | string
  production_line: number | null
  workshop_name: string
  report_number: string | null
}
export interface PendingReportGroup {
  task_id: string
  task_number: string
  work_date: string
  etag: string
  employee_count: number
  row_count: number
  status: 'PENDING' | 'CONFIRMED'
  can_confirm: boolean
  reports: { id: string; report_number: string }[]
  rows: PendingWorkReportLine[]
}
const path = '/api/v1/workshop-reporting/pending-work-reports/'

export async function fetchPendingCount() {
  const result = (await apiClient.get<{ data: { count: number } }>(path + 'count/')).data.data?.count
  if (!Number.isInteger(result) || result < 0) throw new Error('未能读取今日未核实数量')
  return result
}

export async function fetchPendingReports(date: string, page: number, status: PendingReportGroup['status']) {
  const { data } = await apiClient.get<{ data: PendingReportGroup[]; meta: { total: number; page: number; page_size: number } }>(path + 'groups/', {
    params: { date, page, page_size: 20, status },
  })
  if (!Array.isArray(data.data) || data.data.some(group => !group.task_id || !group.etag || group.work_date !== date || group.status !== status
    || !Array.isArray(group.rows) || !group.rows.length || group.rows.length !== group.row_count || group.rows.some(row => !row.id) || !Array.isArray(group.reports))
    || !data.meta || !Number.isInteger(data.meta.total) || data.meta.total < 0
    || !Number.isInteger(data.meta.page_size) || data.meta.page_size <= 0) throw new Error('报工记录返回不完整，请刷新。')
  return data
}

export async function confirmPendingReport(group: PendingReportGroup, completePlan = false) {
  const { data } = await apiClient.post<{ data: PendingReportGroup }>(path + 'groups/' + group.task_id + '/confirm/', {
    date: group.work_date, row_ids: group.rows.map(row => row.id), ...(completePlan ? { confirm_plan_completion: true } : {}),
  }, {
    headers: { 'If-Match': group.etag },
  })
  if (data.data?.task_id !== group.task_id || data.data.work_date !== group.work_date || data.data.status !== 'CONFIRMED') throw new Error('未收到核实结果，请刷新记录。')
}
