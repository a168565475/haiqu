import { isAxiosError } from 'axios'
import { apiClient } from './request'
import type { AttendanceMatrixQuery, AttendanceMonthSubmission, AttendanceRules, DeductionRule, EmployeePayrollProfileListResponse, PayrollItemRow, PayrollMonthResponse, QuickSyncResult, RuleScheduleItem, RuleScheduleListResponse, ScheduleDay, SocialSecurityConfigResponse, SocialSecurityScheme, TaxScheme, WorkbenchConfig, WorkbenchDayAttachment, WorkbenchMatrixData } from '@/types/attendance'

const root = '/api/v1/attendance/'
const options = (signal?: AbortSignal) => ({ timeout: 20000, signal })

export async function getAttendanceRules(month: string, signal?: AbortSignal): Promise<AttendanceRules> {
  return (await apiClient.get<{ data: AttendanceRules }>(root + 'rules/', { ...options(signal), params: { month } })).data.data
}

export async function getAttendanceMatrix(
  params: AttendanceMatrixQuery,
  signal?: AbortSignal,
): Promise<WorkbenchMatrixData> {
  return (await apiClient.get<{ data: WorkbenchMatrixData }>(root + 'matrix/', { ...options(signal), params })).data.data
}

export async function saveAttendanceDayOverride(payload: {
  user_id: string
  work_date: string
  punch_in?: string
  punch_out?: string
  work_hours?: number | null
  status_override?: string
  fine_amount?: number
  fine_reason?: string
  advance_amount?: number
  advance_reason?: string
  remark?: string
  clear?: boolean
}): Promise<void> {
  await apiClient.put(root + 'matrix/override/', payload, { timeout: 20000 })
}

export async function uploadAttendanceDayAttachment(payload: {
  user_id: string
  work_date: string
  file: File
  caption?: string
}): Promise<WorkbenchDayAttachment> {
  const form = new FormData()
  form.append('user_id', payload.user_id)
  form.append('work_date', payload.work_date)
  form.append('file', payload.file)
  if (payload.caption) form.append('caption', payload.caption)
  return (
    await apiClient.post<{ data: WorkbenchDayAttachment }>(root + 'matrix/override/attachments/', form, {
      timeout: 30000,
    })
  ).data.data
}

export async function deleteAttendanceDayAttachment(attachmentId: string): Promise<void> {
  await apiClient.delete(root + `matrix/override/attachments/${encodeURIComponent(attachmentId)}/`, { timeout: 20000 })
}

export async function saveAttendanceSalaryAdjustment(payload: {
  month: string
  user_id: string
  pay_type?: 'HOURLY' | 'PIECE' | 'MIXED'
  base_salary?: number | null
  full_attendance_bonus?: number | null
  social_security_personal?: number | null
  bonus?: number | null
  remark?: string
}): Promise<void> {
  await apiClient.put(root + 'matrix/salary/', payload, { timeout: 20000 })
}

export async function quickSyncAttendance(payload: { month: string; sync_employees: boolean }): Promise<QuickSyncResult> {
  return (await apiClient.post<{ data: QuickSyncResult }>(root + 'quick-sync/', payload, { timeout: 120000 })).data.data
}

export async function submitAttendanceMonth(payload: {
  month: string
  action: 'SUBMIT' | 'RECALL'
  remark?: string
}): Promise<{ submission: AttendanceMonthSubmission; wecom_notified: string[] }> {
  return (
    await apiClient.post<{ data: { submission: AttendanceMonthSubmission; wecom_notified: string[] } }>(
      root + 'matrix/submit/',
      payload,
      { timeout: 30000 },
    )
  ).data.data
}

export async function saveAttendanceWorkbenchConfig(
  payload: Partial<WorkbenchConfig> & {
    contacts_secret?: string
    clear_contacts_secret?: boolean
    contacts_callback_token?: string
    contacts_callback_aes_key?: string
  },
): Promise<WorkbenchConfig> {
  return (await apiClient.put<{ data: WorkbenchConfig }>(root + 'workbench-config/', payload, { timeout: 20000 })).data.data
}

export async function exportAttendanceMatrixBlob(params: AttendanceMatrixQuery): Promise<Blob> {
  const response = await apiClient.get<Blob>(root + 'matrix/export/', {
    params,
    responseType: 'blob',
    timeout: 30000,
  })
  return response.data
}

export async function getDeductionRule(): Promise<DeductionRule> {
  return (await apiClient.get<{ data: DeductionRule }>(root + 'deduction-rules/', { timeout: 20000 })).data.data
}

export async function saveDeductionRule(payload: Partial<DeductionRule>): Promise<DeductionRule> {
  return (await apiClient.put<{ data: DeductionRule }>(root + 'deduction-rules/', payload, { timeout: 20000 })).data.data
}

export async function getEmployeePayrollProfiles(params: {
  scope?: 'all' | 'factory' | 'non_factory' | 'left'
  search?: string
  department?: string
}): Promise<EmployeePayrollProfileListResponse> {
  return (await apiClient.get<{ data: EmployeePayrollProfileListResponse }>(root + 'payroll-profiles/', { params, timeout: 20000 })).data.data
}

export async function bulkSaveEmployeePayrollProfiles(items: Array<{
  employee_id: string
  is_factory_payroll?: boolean | null
  pay_type?: string
  base_salary?: number
  full_attendance_bonus?: number | null
  social_security_personal?: number
  special_additional_deduction?: number
  payroll_remark?: string
}>): Promise<{ saved: number }> {
  return (await apiClient.put<{ data: { saved: number } }>(root + 'payroll-profiles/bulk/', { items }, { timeout: 30000 })).data.data
}

export async function updateEmployeeEmploymentStatus(
  employeeId: string,
  payload: { action: 'LEAVE' | 'REINSTATE'; left_at?: string | null; sync_to_wecom?: boolean },
): Promise<{
  employee_id: string
  display_name: string
  status: string
  left_at: string | null
  wecom_sync?: { synced: boolean; skipped?: boolean; message: string }
}> {
  return (
    await apiClient.post<{
      data: {
        employee_id: string
        display_name: string
        status: string
        left_at: string | null
        wecom_sync?: { synced: boolean; skipped?: boolean; message: string }
      }
    }>(
      root + `payroll-profiles/${encodeURIComponent(employeeId)}/employment-status/`,
      payload,
      { timeout: 20000 },
    )
  ).data.data
}

export async function getPayrollMonth(params: {
  month: string
  department?: string
  search?: string
}): Promise<PayrollMonthResponse> {
  return (await apiClient.get<{ data: PayrollMonthResponse }>(root + 'payroll/', { params, timeout: 20000 })).data.data
}

export async function generatePayrollMonth(payload: { month: string; pay_date?: string | null }): Promise<{ month: string; created: number; updated: number }> {
  return (await apiClient.post<{ data: { month: string; created: number; updated: number } }>(root + 'payroll/generate/', payload, { timeout: 30000 })).data.data
}

export async function updatePayrollItem(
  itemId: string,
  payload: Partial<PayrollItemRow> & { reset_income_tax?: boolean },
): Promise<PayrollItemRow> {
  return (await apiClient.put<{ data: PayrollItemRow }>(root + `payroll/items/${encodeURIComponent(itemId)}/`, payload, { timeout: 20000 })).data.data
}

export async function updatePayrollBatchStatus(payload: {
  month: string
  status: 'DRAFT' | 'CONFIRMED' | 'PAID'
  pay_date?: string | null
  remark?: string
}): Promise<void> {
  await apiClient.post(root + 'payroll/status/', payload, { timeout: 20000 })
}

export async function exportPayrollExcelBlob(params: {
  directory?: string
  month: string
  department?: string
  search?: string
}): Promise<Blob> {
  const response = await apiClient.get<Blob>(root + 'payroll/export/', {
    params,
    responseType: 'blob',
    timeout: 30000,
  })
  return response.data
}

export async function getRuleSchedules(month: string): Promise<RuleScheduleListResponse> {
  return (await apiClient.get<{ data: RuleScheduleListResponse }>(root + 'rule-schedules/', { params: { month }, timeout: 20000 })).data.data
}

export async function createRuleSchedule(payload: {
  month: string
  name: string
  is_default: boolean
  departments: string[]
  days: ScheduleDay[]
  source_rule_id?: number | null
  source_rule_name?: string
}): Promise<RuleScheduleItem> {
  return (await apiClient.post<{ data: RuleScheduleItem }>(root + 'rule-schedules/', payload, { timeout: 20000 })).data.data
}

export async function updateRuleSchedule(
  id: string,
  payload: {
    month: string
    name: string
    is_default: boolean
    departments: string[]
    days: ScheduleDay[]
    source_rule_id?: number | null
    source_rule_name?: string
  },
): Promise<RuleScheduleItem> {
  return (await apiClient.put<{ data: RuleScheduleItem }>(root + `rule-schedules/${encodeURIComponent(id)}/`, payload, { timeout: 20000 })).data.data
}

export async function deleteRuleSchedule(id: string): Promise<void> {
  await apiClient.delete(root + `rule-schedules/${encodeURIComponent(id)}/`, { timeout: 20000 })
}

export interface EmploymentRosterRow {
  workshop_name?: string
  employee_id: string
  employee_code: string
  display_name: string
  department_name: string
  status: 'ACTIVE' | 'LEFT'
  hired_at: string | null
  left_at: string | null
}

export async function getEmploymentRoster(params: {
  scope?: 'active' | 'left'
  search?: string
}): Promise<{ counts: { active: number; left: number }; rows: EmploymentRosterRow[] }> {
  return (
    await apiClient.get<{ data: { counts: { active: number; left: number }; rows: EmploymentRosterRow[] } }>(
      root + 'employment-roster/',
      { params, timeout: 20000 },
    )
  ).data.data
}

export async function getSocialSecurityConfig(): Promise<SocialSecurityConfigResponse> {
  return (await apiClient.get<{ data: SocialSecurityConfigResponse }>(root + 'social-security/', { timeout: 20000 })).data.data
}

export async function saveSocialSecurityConfig(payload: {
  scheme?: SocialSecurityScheme
  employee_tiers: Array<{ employee_id: string; tier: 'FULL' | 'MEDICAL' | 'NONE' }>
  tax_scheme?: TaxScheme
  employee_tax_settings?: Array<{
    employee_id: string
    income_tax_enabled?: boolean
    special_additional_deduction?: number
  }>
}): Promise<{ updated: number; full_personal: number; medical_personal: number; tax_scheme?: TaxScheme }> {
  return (await apiClient.put<{ data: { updated: number; full_personal: number; medical_personal: number; tax_scheme?: TaxScheme } }>(root + 'social-security/', payload, { timeout: 30000 })).data.data
}

export function workbenchError(error: unknown): string {
  if (isAxiosError(error) && error.response?.data) {
    const data = error.response.data as { error?: { message?: unknown }; detail?: unknown; message?: unknown }
    const msg = data.error?.message ?? data.detail ?? data.message
    if (typeof msg === 'string' && msg.trim()) return msg.trim()
  }
  return attendanceError(error)
}

export function attendanceError(error: unknown): string {
  if (!isAxiosError(error) || !error.response) return '请求结果未确认，请重新读取后再操作。'
  const status = error.response.status
  if (status === 401) return '登录状态已失效，请重新登录。'
  if (status === 403) return '当前账号无权访问考勤或执行此操作。'
  if (status === 409 || status === 412) return '数据或同步进度已变化，请重新读取最新版本后继续。'
  if (status === 428) return '缺少数据版本，请重新读取后再操作。'
  if (status === 429) return '请求频繁，请稍后重试。'
  if (status === 400) return '月份、筛选或月度安排无效，请核对；规则来源过期时请重新读取。'
  if (status === 404) return '未找到该月份或成员的可用记录。'
  if (status === 502) return '企业微信打卡接口读取失败，请检查打卡接口授权、应用可见范围和可信 IP，或稍后重试。'
  return '考勤服务暂时不可用，请稍后重试；已有成功数据仍保留。'
}
