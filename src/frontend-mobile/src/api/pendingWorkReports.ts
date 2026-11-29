import { apiClient } from '@/utils/request'

export interface PendingWorkReport {
  id: string
  etag: string
  employee_name: string
  work_date: string
  task_number: string
  product_name: string
  operation_name: string
  display_name: string
  unit: string
  quantity: number | string
  production_line: number | null
  workshop_name: string
  status: 'PENDING' | 'CONFIRMED'
  can_confirm: boolean
}
const path = '/api/v1/workshop-reporting/pending-work-reports/'

export async function fetchPendingCount() {
  const result = (await apiClient.get<{ data: { count: number } }>(path + 'count/')).data.data?.count
  if (!Number.isInteger(result) || result < 0) throw new Error('未能读取今日未核实数量')
  return result
}

export async function fetchPendingReports(date: string, page: number, status: PendingWorkReport['status']) {
  const { data } = await apiClient.get<{ data: PendingWorkReport[]; meta: { total: number; page: number; page_size: number } }>(path, {
    params: { date, page, page_size: 20, status },
  })
  if (!Array.isArray(data.data) || !data.meta || !Number.isInteger(data.meta.total) || data.meta.total < 0
    || !Number.isInteger(data.meta.page_size) || data.meta.page_size <= 0) throw new Error('报工记录返回不完整，请刷新。')
  return data
}

export async function confirmPendingReport(row: PendingWorkReport, completePlan = false) {
  const { data } = await apiClient.post<{ data: PendingWorkReport }>(path + row.id + '/confirm/', completePlan ? { confirm_plan_completion: true } : {}, {
    headers: { 'If-Match': row.etag },
  })
  if (data.data?.id !== row.id || data.data.status !== 'CONFIRMED') throw new Error('未收到核实结果，请刷新记录。')
}
