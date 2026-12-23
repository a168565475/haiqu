export interface AttendancePage<T> {
  data: T[]
  count: number
  page: number
  page_size: number
}

export type AttendanceTab = 'monthly' | 'daily' | 'raw'
export interface AttendanceQuery {
  month: string
  search?: string
  department?: string
  user_id?: string
  binding?: 'BOUND' | 'UNBOUND'
  status?: 'RETURNED' | 'NOT_RETURNED'
  date?: string
  page?: number
  page_size?: number
}

export interface SyncRun {
  id: string
  month: string
  status: 'PENDING' | 'RUNNING' | 'FAILED' | 'SUCCESS' | 'INVALIDATED'
  phase: string
  completed_steps: number
  total_steps: number
  scanned_members: number
  error_code: string
  error_message: string
  can_retry: boolean
  etag: string
  created_at: string
  updated_at: string
}

export interface AttendanceOverview {
  month: string
  corp_id: string
  has_data: boolean
  last_synced_at: string | null
  scanned_members: number
  attendance_members: number
  raw_count: number
  daily_count: number
  monthly_count: number
  source_start: string | null
  source_end: string | null
  departments: string[]
  current_run: SyncRun | null
  history_notice: string
}

export interface MonthlyRow {
  user_id: string
  name: string
  department_name: string
  employee_id: string | null
  employee_name: string | null
  record_status: 'RETURNED' | 'NOT_RETURNED'
  work_days: number | null
  standard_work_sec: number | null
  regular_work_sec: number | null
  late_count: number | null
  early_count: number | null
  missing_count: number | null
  sp_items?: AbsenceItem[] | null
  overwork_info?: MonthlyOvertime | null
}

export interface ExceptionItem { type: number; count: number | null }
export interface AbsenceItem {
  type: number
  vacation_id: number | null
  count: number | null
  duration: number | null
  time_type: number | null
  name: string | null
}
export interface DailyOvertime {
  ot_status?: number | null
  ot_duration?: number | null
  exception_duration?: number[] | null
  workday_over_as_vacation?: number | null
  workday_over_as_money?: number | null
  restday_over_as_vacation?: number | null
  restday_over_as_money?: number | null
  holiday_over_as_vacation?: number | null
  holiday_over_as_money?: number | null
}
export interface MonthlyOvertime {
  workday_over_sec?: number | null
  restdays_over_sec?: number | null
  holidays_over_sec?: number | null
  workdays_over_as_vacation?: number | null
  workdays_over_as_money?: number | null
  restdays_over_as_vacation?: number | null
  restdays_over_as_money?: number | null
  holidays_over_as_vacation?: number | null
  holidays_over_as_money?: number | null
}
export interface DailyRow {
  id: string
  date: string
  user_id: string
  name: string
  department_name: string
  group_name: string
  schedule_name: string
  checkin_count: number | null
  standard_work_sec: number | null
  regular_work_sec: number | null
  exceptions: ExceptionItem[] | null
  sp_items?: AbsenceItem[] | null
  ot_info?: DailyOvertime | null
}

export interface RawRow {
  id: string
  date: string
  user_id: string
  name: string
  department_name: string
  checkin_time: string
  checkin_type: string
  group_name: string
  exceptions: string[]
}

export interface CalendarDay {
  date: string
  report_returned: boolean
  checkin_count: number | null
  states: string[]
  exceptions: ExceptionItem[] | null
  raw: RawRow[]
  schedule: ScheduleDay | null
  source_summaries?: CalendarSourceSummary[] | null
}
export interface CalendarSourceSummary {
  record_id: string | null
  sp_items?: AbsenceItem[] | null
  ot_info?: DailyOvertime | null
}
export interface AttendanceCalendar {
  month: string
  user_id: string
  name: string
  days: CalendarDay[]
}

export interface VacationItem {
  id: number
  name: string | null
  time_attr: number | null
  duration_type: number | null
  quota_type: number | null
  perday_duration: number | null
  assignduration: number | null
  real_assignduration: number | null
  usedduration: number | null
  leftduration: number | null
}
export interface AttendanceVacation {
  user_id: string
  fetched_at: string
  is_current: true
  items: VacationItem[]
}

export type ScheduleKind = 'WORK' | 'REST' | 'UNSET'
export interface SchedulePeriod { start_sec: number; end_sec: number }
export interface ScheduleDay { date: string; kind: ScheduleKind; periods: SchedulePeriod[] }
export interface ScheduleSource { rule_id: number; rule_name: string; fetched_at: string; warnings: string[] }
export interface AttendanceSchedule {
  month: string
  configured: boolean
  days: ScheduleDay[]
  source: ScheduleSource | null
  import_token: string | null
  etag: string
}
export interface AttendanceRuleOption {
  id: number
  name: string
  type: number
  can_import: boolean
  reason: string
  days: ScheduleDay[]
  warnings: string[]
  import_token: string | null
}
export interface AttendanceRules { rules: AttendanceRuleOption[]; fetched_at: string }

export interface WorkbenchRawPunch {
  time: string
  type: string
  exceptions: string[]
  group_name: string
}

export interface WorkbenchDayAttachment {
  id: string
  original_name: string
  size_bytes: number
  content_type: string
  caption: string
  preview_url: string
  created_at: string | null
}

export interface WorkbenchDailyFineItem {
  date: string
  amount: number
  reason: string
  attachment_count: number
}

export interface WorkbenchDayOverride {
  punch_in: string
  punch_out: string
  work_hours: number | null
  status_override: '' | 'NORMAL' | 'LEAVE' | 'HALF_LEAVE' | 'OUTSIDE' | 'EXEMPT' | 'REST' | 'ABSENT'
  fine_amount?: number
  fine_reason?: string
  advance_amount?: number
  advance_reason?: string
  remark: string
  attachments?: WorkbenchDayAttachment[]
}

export interface WorkbenchDailySummary {
  checkin_count: number | null
  group_name: string
  schedule_name: string
  exceptions: string[]
  sp_items: AbsenceItem[]
  ot_info: DailyOvertime | null
}

export interface WorkbenchDayCell {
  date: string
  in_time: string
  in_warn: boolean
  out_time: string
  out_warn: boolean
  label: string
  hours: number
  overtime_hours?: number
  is_abnormal: boolean
  is_empty: boolean
  has_override: boolean
  override_status: string
  missing_punch: boolean
  absent_flag: boolean
  leave_kind: string
  fine_amount?: number
  advance_amount?: number
  attachment_count?: number
  override: WorkbenchDayOverride | null
  raw_punches: WorkbenchRawPunch[]
  daily_summary: WorkbenchDailySummary | null
}

export interface WorkbenchSalaryInfo {
  base_salary: number
  required_days: number
  daily_rate: number
  absent_days: number
  half_deduct_days: number
  deduct_days: number
  deduct_amount: number
  full_attendance_bonus_config: number
  full_attendance_bonus: number
  bonus: number
  daily_fine_total?: number
  daily_fines?: WorkbenchDailyFineItem[]
  daily_advance_total?: number
  daily_advances?: WorkbenchDailyFineItem[]
  final_salary: number
  salary_configured?: boolean
}

export interface WorkbenchEmployeeRow {
  user_id: string
  name: string
  department_name: string
  department_ids: string[]
  workshop_name: string
  employee_id: string | null
  employee_code: string | null
  schedule_rule_name?: string
  rest_dates?: string[]
  left_at?: string | null
  pay_type?: PayType
  social_security_personal?: number
  daily_fine_total?: number
  daily_fines?: WorkbenchDailyFineItem[]
  daily_advance_total?: number
  daily_advances?: WorkbenchDailyFineItem[]
  attendance_days: number
  total_hours: number
  overtime_hours?: number
  late_count: number
  early_count: number
  missing_count: number
  abnormal_days: number
  cells: Record<string, WorkbenchDayCell>
  salary?: WorkbenchSalaryInfo
}

export interface WorkbenchConfig {
  default_base_salary: number
  default_full_attendance_bonus: number
  auto_sync_employees: boolean
  nightly_push_enabled: boolean
  nightly_push_user_ids: string[]
  sync_leave_to_wecom?: boolean
  has_contacts_secret?: boolean
  has_contacts_callback_token?: boolean
  has_contacts_callback_aes_key?: boolean
  contacts_callback_url?: string
}

export interface AttendanceMatrixQuery {
  month: string
  department?: string
  directory?: string
  search?: string
  only_abnormal?: boolean
  include_empty?: boolean
  factory_only?: boolean
}

export interface WorkbenchSummary {
  employee_count: number
  total_attendance_days: number
  total_hours: number
  abnormal_employees: number
  total_salary?: number
}

export interface AttendanceMonthSubmission {
  submitted: boolean
  submitted_at: string | null
  submitted_by_name: string
  remark: string
}

export interface WorkbenchMatrixData {
  month: string
  days_in_month: number
  work_dates: string[]
  rest_dates: string[]
  has_data: boolean
  last_synced_at: string | null
  submission?: AttendanceMonthSubmission
  available_months: string[]
  departments: string[]
  department_tree: EmployeePayrollProfileListResponse['department_tree']
  directory_summaries: Record<string, WorkbenchSummary>
  summary: WorkbenchSummary
  can_sync_employees: boolean
  config?: WorkbenchConfig
  employees: WorkbenchEmployeeRow[]
}

export interface QuickSyncResult {
  month: string
  run_id: string
  status: string
  scanned_members: number
  raw_count: number
  daily_count: number
  monthly_count: number
  employee_sync: {
    total_directory_members: number
    created_employees: number
    created_names: string[]
    updated_bindings: number
    mapped_departments: number
  } | null
  finished_at: string | null
}

export type PayType = 'HOURLY' | 'PIECE' | 'MIXED'

export interface DeductionRule {
  included_departments: string[]
  excluded_departments: string[]
  workday_basis: 'SCHEDULE' | 'FIXED_26' | 'FIXED_21_75'
  default_full_attendance_bonus: number
  late_mode: 'PER_MINUTE' | 'NONE' | 'FIXED' | 'FREE_THEN_FIXED'
  late_grace_minutes: number
  late_per_minute_amount: number
  late_free_times: number
  late_amount: number
  early_mode: 'PER_MINUTE' | 'NONE' | 'FIXED' | 'FREE_THEN_FIXED'
  early_grace_minutes: number
  early_per_minute_amount: number
  early_free_times: number
  early_amount: number
  missing_free_patches: number
  missing_mode: 'HALF_DAY' | 'FIXED' | 'NONE'
  missing_amount: number
  absent_mode: 'DAILY_RATE' | 'MULTIPLIER' | 'FIXED' | 'NONE'
  absent_multiplier: number
  absent_amount: number
  leave_mode: 'OVER_REST_QUOTA' | 'DAILY_RATE' | 'FIXED' | 'NONE'
  monthly_free_rest_days: number
  leave_amount: number
  full_bonus_disqualifiers: ('ABSENT' | 'LEAVE' | 'MISSING' | 'LATE' | 'EARLY')[]
  full_bonus_max_late: number
  full_bonus_max_early: number
}

export interface EmployeePayrollProfileRow {
  employee_id: string
  employee_code: string
  display_name: string
  department_name: string
  department_ids: string[]
  wecom_user_id: string
  workshop_name: string
  status?: string
  left_at?: string | null
  in_factory: boolean
  is_factory_payroll: boolean | null
  pay_type: PayType
  base_salary: number
  full_attendance_bonus: number | null
  effective_full_attendance_bonus: number
  social_security_personal: number
  special_additional_deduction?: number
  payroll_remark: string
  has_profile: boolean
}

export interface EmployeePayrollProfileListResponse {
  counts: { all: number; factory: number; non_factory: number; left: number }
  departments: string[]
  department_tree: { id: string; unit_code: string; unit_name: string; parent_id: string | null }[]
  default_full_attendance_bonus: number
  rows: EmployeePayrollProfileRow[]
}

export interface PayrollDeductionDetail {
  basis_days?: number
  daily_rate?: number
  late_minutes?: number
  early_minutes?: number
  patch_count?: number
  free_patches_limit?: number
  billable_leave_days?: number
  late_deduction?: number
  early_deduction?: number
  missing_deduction?: number
  absent_deduction?: number
  leave_deduction?: number
  total_deduction?: number
  full_bonus_standard?: number
  full_bonus_earned?: number
  disqualified_reasons?: string[]
  daily_fine_total?: number
  daily_fines?: WorkbenchDailyFineItem[]
  daily_advance_total?: number
  daily_advances?: WorkbenchDailyFineItem[]
  tax_detail?: {
    tax_enabled?: boolean
    months: number
    current_gross: number
    current_social_security: number
    current_special_deduction: number
    cum_gross: number
    cum_standard_deduction: number
    cum_social_security: number
    cum_special_deduction: number
    cum_taxable_income: number
    tax_rate: number
    quick_deduction: number
    cum_tax: number
    ytd_prior_tax: number
    month_tax: number
    applied_tax: number
    manual_override: boolean
  }
}

export interface PayrollItemRow {
  id: string
  employee_id: string | null
  user_id: string
  employee_name: string
  department_name: string
  department_ids?: string[]
  workshop_name?: string
  pay_type: PayType
  required_days: number
  attendance_days: number
  total_hours: number
  overtime_hours?: number
  late_count: number
  early_count: number
  missing_count: number
  absent_days: number
  leave_days: number
  base_salary: number
  piece_work_amount: number
  piece_work_source: 'MANUAL' | 'REPORTING'
  bonus_amount: number
  overtime_amount: number
  full_attendance_bonus: number
  attendance_deduction: number
  attendance_deduction_detail: PayrollDeductionDetail
  fine_amount: number
  gross_salary: number
  social_security_amount: number
  social_security_company: number
  special_additional_deduction: number
  income_tax_amount: number
  manual_income_tax: boolean
  post_tax_deduction: number
  net_salary: number
  manual_full_bonus: boolean
  manual_deduction: boolean
  remark: string
}

export interface PayrollBatchInfo {
  id: string | null
  month: string
  pay_date: string
  status: 'DRAFT' | 'CONFIRMED' | 'PAID'
  remark: string
  confirmed_at: string | null
  paid_at: string | null
}

export interface PayrollMonthResponse {
  month: string
  exists: boolean
  attendance_submission?: AttendanceMonthSubmission
  batch: PayrollBatchInfo
  rule: DeductionRule
  departments: string[]
  department_tree?: EmployeePayrollProfileListResponse['department_tree']
  summary: {
    employee_count: number
    base_salary_total: number
    piece_work_total: number
    extra_total: number
    deduction_total: number
    gross_salary_total: number
    social_security_total: number
    income_tax_total: number
    post_tax_deduction_total: number
    company_social_security_total: number
    company_total_cost: number
    net_salary_total: number
  }
  items: PayrollItemRow[]
}

export interface RuleScheduleItem {
  id: string
  month: string
  name: string
  is_default: boolean
  departments: string[]
  days: ScheduleDay[]
  source_rule_id: number | null
  source_rule_name: string
  updated_at: string | null
}

export interface RuleScheduleListResponse {
  month: string
  items: RuleScheduleItem[]
  legacy: {
    name: string
    days: ScheduleDay[]
    source_rule_id: number | null
    source_rule_name: string
  } | null
  department_options: string[]
  wecom_rules: AttendanceRuleOption[]
}

export interface SocialSecurityScheme {
  pension_company: number
  pension_personal: number
  unemployment_company: number
  unemployment_personal: number
  injury_company: number
  medical_company: number
  medical_personal: number
}

export interface TaxScheme {
  enabled: boolean
  monthly_threshold: number
}

export interface TaxBracketRow {
  level: number
  range: string
  rate: number
  quick_deduction: number
}

export interface SocialSecurityEmployeeRow {
  employee_id: string
  display_name: string
  department_name: string
  department_ids: string[]
  workshop_name: string
  in_factory: boolean
  social_security_personal: number
  tier: 'FULL' | 'MEDICAL' | 'NONE' | 'CUSTOM'
  income_tax_enabled?: boolean
  special_additional_deduction?: number
}

export interface SocialSecurityConfigResponse {
  department_tree: EmployeePayrollProfileListResponse['department_tree']
  scheme: SocialSecurityScheme
  tax_scheme?: TaxScheme
  tax_brackets?: TaxBracketRow[]
  totals: {
    full_personal: number
    full_company: number
    full_total: number
    medical_personal: number
    medical_company: number
    medical_total: number
  }
  employees: SocialSecurityEmployeeRow[]
}
