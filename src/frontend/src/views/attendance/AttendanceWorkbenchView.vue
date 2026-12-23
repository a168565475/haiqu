<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue'
import {
  ElButton,
  ElCheckbox,
  ElDatePicker,
  ElForm,
  ElFormItem,
  ElImage,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElRadioButton,
  ElRadioGroup,
  ElSelect,
  ElSwitch,
  ElTag,
} from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { onPageReturn } from '@/composables/usePageActive'
import { useAuthStore } from '@/stores/auth'
import * as api from '@/api/attendance'
import type {
  PayType,
  QuickSyncResult,
  WorkbenchConfig,
  WorkbenchDayAttachment,
  WorkbenchDayCell,
  WorkbenchEmployeeRow,
  WorkbenchMatrixData,
} from '@/types/attendance'
import AttendanceEmploymentRosterDialog from './AttendanceEmploymentRosterDialog.vue'
import AttendanceRuleScheduleDialog from './AttendanceRuleScheduleDialog.vue'
import EmployeeDirectoryLayout from '@/views/employees/EmployeeDirectoryLayout.vue'
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments'
import { currentMonth, shanghaiDateTime, validMonth } from './attendancePresentation'

const auth = useAuthStore()
const permitted = computed(() => auth.hasPermission('attendance.view_attendance'))
const canWrite = computed(() => permitted.value && auth.hasPermission('attendance.sync_attendance'))
const canSchedule = computed(() => permitted.value && auth.hasPermission('attendance.manage_schedule'))
const canSeePay = computed(() => permitted.value && !forbidden.value && !!auth.user?.is_superuser)

const forbidden = ref(false)
const viewMode = ref<'monthly' | 'list'>('monthly')
const month = ref(currentMonth())
const isPastMonth = computed(() => month.value < currentMonth())
const department = ref('all')
const keyword = ref('')
const appliedSearch = ref('')
const onlyAbnormal = ref(false)
const includeEmpty = ref(false)
const factoryOnly = ref(true)
const rosterDialog = ref(false)
const eventLogDialog = ref(false)

const matrix = shallowRef<WorkbenchMatrixData | null>(null)
const salaryDialogEmp = ref<WorkbenchEmployeeRow | null>(null)
const salaryDialogOpen = ref(false)
function openSalaryDialog(emp: WorkbenchEmployeeRow) {
  salaryDialogEmp.value = emp
  salaryDialogOpen.value = true
}
const loading = ref(false)
const errorMessage = ref('')
const syncing = ref(false)
const submittingMonth = ref(false)
const exporting = ref(false)
const syncReceipt = ref<QuickSyncResult | null>(null)
const scheduleDialog = ref(false)
const syncEmployees = computed(() => canWrite.value && !!matrix.value?.can_sync_employees)
const hasFilters = computed(() => !!(department.value !== 'all' || appliedSearch.value || onlyAbnormal.value))
const query = computed(() => ({
  month: month.value,
  ...(appliedSearch.value ? { search: appliedSearch.value } : {}),
  ...(onlyAbnormal.value ? { only_abnormal: true } : {}),
  ...(includeEmpty.value ? { include_empty: true } : {}),
  factory_only: factoryOnly.value,
}))

// 工资弹窗草稿（计薪方式 + 基础工资 + 奖金 + 个人社保，双向同步员工档案）
const bonusDrafts = ref<Record<string, number>>({})
const baseSalaryDrafts = ref<Record<string, number>>({})
const payTypeDrafts = ref<Record<string, PayType>>({})
const socialSecurityDrafts = ref<Record<string, number>>({})
const savingSalaryUser = ref<string | null>(null)

// 单格修正/补录/当日扣款与凭证图片弹窗
const cellDialog = ref(false)
const cellSaving = ref(false)
const cellUploading = ref(false)
const cellDeletingAttId = ref<string | null>(null)
const cellFileInput = ref<HTMLInputElement | null>(null)
const activeCellEmp = ref<WorkbenchEmployeeRow | null>(null)
const activeCell = ref<WorkbenchDayCell | null>(null)
const cellAttachments = ref<WorkbenchDayAttachment[]>([])
const cellForm = reactive({
  user_id: '',
  work_date: '',
  punch_in: '',
  punch_out: '',
  work_hours: null as number | null,
  status_override: '',
  fine_amount: 0,
  fine_reason: '',
  advance_amount: 0,
  advance_reason: '',
  remark: '',
})
const cellPreviewUrls = computed(() => cellAttachments.value.map(a => a.preview_url))

// 工作台配置弹窗（默认底薪/全勤奖/每晚推送人）
const configDialog = ref(false)
const configSaving = ref(false)
const configForm = reactive({
  default_base_salary: 0,
  default_full_attendance_bonus: 100,
  auto_sync_employees: true,
  nightly_push_enabled: true,
  nightly_push_user_ids_text: '',
  sync_leave_to_wecom: true,
  has_contacts_secret: false,
  contacts_secret: '',
  has_contacts_callback_token: false,
  has_contacts_callback_aes_key: false,
  contacts_callback_token: '',
  contacts_callback_aes_key: '',
  contacts_callback_url: 'https://erp.cnhitree.com/api/v1/attendance/wecom-contacts-callback/',
})

const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六']

const dayColumns = computed(() => {
  const m = matrix.value?.month || month.value
  const count = matrix.value?.days_in_month || 31
  const restSet = new Set(matrix.value?.rest_dates ?? [])
  const [y, mo] = m.split('-').map(Number)
  return Array.from({ length: count }, (_, idx) => {
    const day = idx + 1
    const ymd = `${m}-${String(day).padStart(2, '0')}`
    const dow = new Date(y!, (mo! - 1), day).getDay()
    return {
      day,
      ymd,
      weekday: WEEKDAYS[dow],
      isRest: restSet.has(ymd),
    }
  })
})

const roster = () => matrix.value?.employees ?? []
const { options: departmentOptions, visibleRows: departmentEmployees } = useEmployeeDepartments(
  () => matrix.value?.department_tree ?? [],
  roster,
  department,
  roster,
)
// 只对考勤月表分组，保留部门筛选结果中原有的部门、车间和姓名顺序。
const visibleEmployees = computed(() => {
  const rows = departmentEmployees.value
  return [...rows.filter(emp => emp.pay_type !== 'PIECE'), ...rows.filter(emp => emp.pay_type === 'PIECE')]
})
// 关键词或异常筛选可能让已选部门暂时没有结果，此时不扩大到别的部门。
const departmentLabel = ref('')
watch(department, id => {
  departmentLabel.value = id === 'all' ? '' : departmentOptions.value.find(item => item.id === id)?.label ?? ''
})
// 工资与异常统计沿用服务端的权限及计算口径。
const summary = computed(() => department.value === 'all'
  ? matrix.value?.summary
  : matrix.value?.directory_summaries[department.value],
)

const detailRows = computed(() => {
  const rows: { emp: WorkbenchEmployeeRow; date: string; cell: WorkbenchDayCell }[] = []
  for (const emp of visibleEmployees.value) {
    const dates = Object.keys(emp.cells).sort().reverse()
    for (const d of dates) {
      const cell = emp.cells[d]
      if (cell) rows.push({ emp, date: d, cell })
    }
  }
  return rows
})

const monthlyEventRows = computed(() => {
  const rows: {
    emp: WorkbenchEmployeeRow
    date: string
    cell: WorkbenchDayCell
    fineAmount: number
    advanceAmount: number
    reason: string
    attachments: WorkbenchDayAttachment[]
  }[] = []
  for (const emp of visibleEmployees.value) {
    for (const [d, cell] of Object.entries(emp.cells)) {
      const ov = cell.override
      if (!ov) continue
      const fineAmount = Number(ov.fine_amount || 0)
      const advanceAmount = Number(ov.advance_amount || 0)
      const reasonParts = [ov.fine_reason, ov.advance_reason, ov.remark].map(s => (s || '').trim()).filter(Boolean)
      const reason = Array.from(new Set(reasonParts)).join('；')
      const attachments = ov.attachments ?? []
      if (fineAmount > 0 || advanceAmount > 0 || reason || attachments.length > 0) {
        rows.push({ emp, date: d, cell, fineAmount, advanceAmount, reason, attachments })
      }
    }
  }
  return rows.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : a.emp.name.localeCompare(b.emp.name)))
})

let requestSeq = 0
let controller: AbortController | undefined
let disposed = false

function formatMoney(v?: number | null) {
  return Number(v ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function isEmpRestDay(emp: WorkbenchEmployeeRow, ymd: string, fallbackRest: boolean): boolean {
  const cell = emp.cells[ymd]
  if (cell?.override_status === 'REST') return true
  if (Array.isArray(emp.rest_dates)) return emp.rest_dates.includes(ymd)
  return fallbackRest
}

function cellCornerMarks(cell?: WorkbenchDayCell): Array<{ key: string; text: string; cls: string }> {
  if (!cell) return []
  const marks: Array<{ key: string; text: string; cls: string }> = []
  if ((cell.fine_amount ?? 0) > 0) marks.push({ key: 'fine', text: '扣', cls: 'is-fine' })
  if ((cell.advance_amount ?? 0) > 0) marks.push({ key: 'adv', text: '支', cls: 'is-adv' })
  const ov = cell.override
  if (ov && (ov.punch_in || ov.punch_out || (ov.status_override && ov.status_override !== 'REST'))) {
    marks.push({ key: 'patch', text: '补', cls: 'is-patch' })
  }
  if ((cell.attachment_count ?? 0) > 0) marks.push({ key: 'img', text: '图', cls: 'is-img' })
  return marks
}

function cellTooltip(emp: WorkbenchEmployeeRow, ymd: string, cell?: WorkbenchDayCell, isRest = false): string {
  if (!cell) {
    return `${ymd} · ${emp.name}${isRest ? ' · [休息日]' : ''} · ${canWrite.value ? '点击处理考勤/扣款' : '暂无记录'}`
  }
  const parts: string[] = [ymd, emp.name]
  if (isRest && cell.override_status !== 'REST') parts.push('[休息日]')
  if (cell.label) parts.push(`[${cell.label}]`)
  if (cell.in_time || cell.out_time) parts.push(`上班 ${cell.in_time || '—'} / 下班 ${cell.out_time || '—'}`)
  if ((cell.overtime_hours ?? 0) > 0) parts.push(`加班 ${cell.overtime_hours}小时`)
  if ((cell.fine_amount ?? 0) > 0) parts.push(`当日扣款 ¥${cell.fine_amount}`)
  if (cell.override?.fine_reason) parts.push(`扣款事由：${cell.override.fine_reason}`)
  if ((cell.advance_amount ?? 0) > 0) parts.push(`当日预支 ¥${cell.advance_amount}`)
  if (cell.override?.advance_reason) parts.push(`预支说明：${cell.override.advance_reason}`)
  if ((cell.attachment_count ?? 0) > 0) parts.push(`凭证图片 ${cell.attachment_count} 张`)
  if (cell.daily_summary?.exceptions?.length) parts.push(`企微异常：${cell.daily_summary.exceptions.join('、')}`)
  if (cell.override?.remark) parts.push(`备注：${cell.override.remark}`)
  return parts.join(' · ')
}

async function loadMatrix() {
  if (disposed || !permitted.value || forbidden.value || !validMonth(month.value)) return
  controller?.abort()
  controller = new AbortController()
  const seq = ++requestSeq
  const signal = controller.signal
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await api.getAttendanceMatrix(query.value, signal)
    if (disposed || signal.aborted || seq !== requestSeq) return
    matrix.value = data
    if (!appliedSearch.value && !onlyAbnormal.value && !departmentOptions.value.some(item => item.id === department.value)) {
      department.value = 'all'
    }
    const bDrafts: Record<string, number> = {}
    const sDrafts: Record<string, number> = {}
    const pDrafts: Record<string, PayType> = {}
    const ssDrafts: Record<string, number> = {}
    for (const emp of data.employees) {
      if (!emp.salary || !canSeePay.value) continue
      bDrafts[emp.user_id] = emp.salary.bonus
      sDrafts[emp.user_id] = emp.salary.base_salary
      pDrafts[emp.user_id] = emp.pay_type || 'HOURLY'
      ssDrafts[emp.user_id] = emp.social_security_personal ?? 0
    }
    bonusDrafts.value = bDrafts
    baseSalaryDrafts.value = sDrafts
    payTypeDrafts.value = pDrafts
    socialSecurityDrafts.value = ssDrafts
  } catch (error) {
    if (disposed || signal.aborted || seq !== requestSeq) return
    matrix.value = null
    const status = (error as { response?: { status?: number } })?.response?.status
    if (status === 401 || status === 403) {
      forbidden.value = true
      return
    }
    errorMessage.value = api.workbenchError(error)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function applySearch() {
  appliedSearch.value = keyword.value.trim()
  void loadMatrix()
}

function resetFilters() {
  const willReload = onlyAbnormal.value || includeEmpty.value
  department.value = 'all'
  keyword.value = ''
  appliedSearch.value = ''
  onlyAbnormal.value = false
  includeEmpty.value = false
  if (!willReload) void loadMatrix()
}

async function triggerQuickSync() {
  if (!canWrite.value || syncing.value || loading.value || matrix.value?.month !== month.value) return
  syncing.value = true
  syncReceipt.value = null
  try {
    const res = await api.quickSyncAttendance({
      month: month.value,
      sync_employees: syncEmployees.value,
    })
    syncReceipt.value = res
    const empMsg = res.employee_sync
      ? `，同步员工 ${res.employee_sync.total_directory_members} 人（新建 ${res.employee_sync.created_employees} 人）`
      : ''
    ElMessage.success(`同步完成：考勤 ${res.scanned_members} 人 / 打卡 ${res.raw_count} 条${empMsg}`)
    await loadMatrix()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    syncing.value = false
  }
}

async function triggerMonthSubmission(action: 'SUBMIT' | 'RECALL') {
  const targetMonth = month.value
  if (!canWrite.value || submittingMonth.value || loading.value || !isPastMonth.value ||
      matrix.value?.month !== targetMonth || !matrix.value.has_data) return
  const isSubmit = action === 'SUBMIT'
  try {
    await ElMessageBox.confirm(
      isSubmit
        ? `确认 ${month.value} 考勤已核对无误并提交给财务吗？提交后将通过企业微信自动通知邵晓丽开始核算本月工资。`
        : `确认将 ${month.value} 考勤撤回重新核对吗？`,
      isSubmit ? '提交考勤给财务' : '撤回考勤提交',
      { type: isSubmit ? 'info' : 'warning' },
    )
  } catch {
    return
  }
  if (month.value !== targetMonth || matrix.value?.month !== targetMonth) return
  submittingMonth.value = true
  try {
    const res = await api.submitAttendanceMonth({ month: targetMonth, action })
    if (isSubmit) {
      if (res.wecom_notified.length) {
        ElMessage.success('考勤已提交给财务，已通过企微通知邵晓丽')
      } else {
        ElMessage.warning('考勤已提交给财务，企微通知未确认送达，请联系邵晓丽核对')
      }
    } else {
      ElMessage.success(`已撤回 ${month.value} 考勤提交，可继续修改`)
    }
    await loadMatrix()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    submittingMonth.value = false
  }
}

async function exportExcel() {
  if (exporting.value || loading.value || matrix.value?.month !== month.value) return
  const params = department.value === 'all' ? query.value : { ...query.value, directory: department.value }
  exporting.value = true
  try {
    const blob = await api.exportAttendanceMatrixBlob(params)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `考勤月表-${params.month}.xlsx`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    exporting.value = false
  }
}

function openCellDialog(emp: WorkbenchEmployeeRow, ymd: string) {
  const cell = emp.cells[ymd] ?? null
  activeCellEmp.value = emp
  activeCell.value = cell
  cellForm.user_id = emp.user_id
  cellForm.work_date = ymd
  cellForm.punch_in = cell?.override?.punch_in ?? ''
  cellForm.punch_out = cell?.override?.punch_out ?? ''
  cellForm.work_hours = cell?.override?.work_hours ?? null
  cellForm.status_override = cell?.override?.status_override ?? ''
  cellForm.fine_amount = cell?.override?.fine_amount ?? 0
  cellForm.fine_reason = cell?.override?.fine_reason ?? ''
  cellForm.advance_amount = cell?.override?.advance_amount ?? 0
  cellForm.advance_reason = cell?.override?.advance_reason ?? ''
  cellForm.remark = cell?.override?.remark ?? ''
  cellAttachments.value = [...(cell?.override?.attachments ?? [])]
  cellDialog.value = true
}

function triggerAttachmentPick() {
  cellFileInput.value?.click()
}

async function onAttachmentFilesChange(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length || !canWrite.value || cellUploading.value) return
  cellUploading.value = true
  try {
    let uploadedCount = 0
    for (const file of files) {
      if (cellAttachments.value.length >= 5) {
        ElMessage.warning('单日最多上传 5 张凭证图片')
        break
      }
      const created = await api.uploadAttendanceDayAttachment({
        user_id: cellForm.user_id,
        work_date: cellForm.work_date,
        file,
      })
      cellAttachments.value = [...cellAttachments.value, created]
      uploadedCount += 1
    }
    if (uploadedCount > 0) {
      ElMessage.success(`已上传 ${uploadedCount} 张凭证图片`)
      await loadMatrix()
    }
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    cellUploading.value = false
  }
}

async function removeAttachment(att: WorkbenchDayAttachment) {
  if (!canWrite.value || cellDeletingAttId.value) return
  cellDeletingAttId.value = att.id
  try {
    await api.deleteAttendanceDayAttachment(att.id)
    cellAttachments.value = cellAttachments.value.filter(a => a.id !== att.id)
    ElMessage.success('已删除凭证图片')
    await loadMatrix()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    cellDeletingAttId.value = null
  }
}

async function saveCellOverride(clear = false) {
  if (!canWrite.value || cellSaving.value) return
  cellSaving.value = true
  try {
    await api.saveAttendanceDayOverride({
      user_id: cellForm.user_id,
      work_date: cellForm.work_date,
      punch_in: cellForm.punch_in.trim(),
      punch_out: cellForm.punch_out.trim(),
      work_hours: cellForm.work_hours,
      status_override: cellForm.status_override,
      fine_amount: Number(cellForm.fine_amount || 0),
      fine_reason: cellForm.fine_reason.trim(),
      advance_amount: Number(cellForm.advance_amount || 0),
      advance_reason: cellForm.advance_reason.trim(),
      remark: cellForm.remark.trim(),
      clear,
    })
    ElMessage.success(clear ? '已恢复为企微原始记录' : '已保存当日处理与扣款设置')
    cellDialog.value = false
    await loadMatrix()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    cellSaving.value = false
  }
}

async function saveSalary(emp: WorkbenchEmployeeRow) {
  if (!canSeePay.value || !canWrite.value || !emp.salary || savingSalaryUser.value ||
      loading.value || matrix.value?.month !== month.value || !matrix.value.employees.includes(emp)) return
  savingSalaryUser.value = emp.user_id
  try {
    await api.saveAttendanceSalaryAdjustment({
      month: matrix.value.month,
      user_id: emp.user_id,
      base_salary: Number(baseSalaryDrafts.value[emp.user_id] ?? emp.salary.base_salary),
      bonus: Number(bonusDrafts.value[emp.user_id] ?? 0),
      pay_type: payTypeDrafts.value[emp.user_id] ?? emp.pay_type ?? 'HOURLY',
      social_security_personal: Number(socialSecurityDrafts.value[emp.user_id] ?? emp.social_security_personal ?? 0),
    })
    ElMessage.success(`已保存 ${emp.name} 的设置并同步至员工薪资档案`)
    await loadMatrix()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    savingSalaryUser.value = null
  }
}

function openConfigDialog() {
  const cfg: WorkbenchConfig | undefined = matrix.value?.config
  if (!canSeePay.value || !canWrite.value || !cfg) return
  configForm.default_base_salary = cfg?.default_base_salary ?? 0
  configForm.default_full_attendance_bonus = cfg?.default_full_attendance_bonus ?? 100
  configForm.auto_sync_employees = cfg?.auto_sync_employees ?? true
  configForm.nightly_push_enabled = cfg?.nightly_push_enabled ?? true
  configForm.nightly_push_user_ids_text = (cfg?.nightly_push_user_ids ?? []).join(', ')
  configForm.sync_leave_to_wecom = cfg?.sync_leave_to_wecom ?? true
  configForm.has_contacts_secret = !!cfg?.has_contacts_secret
  configForm.contacts_secret = ''
  configForm.has_contacts_callback_token = !!cfg?.has_contacts_callback_token
  configForm.has_contacts_callback_aes_key = !!cfg?.has_contacts_callback_aes_key
  configForm.contacts_callback_token = ''
  configForm.contacts_callback_aes_key = ''
  configForm.contacts_callback_url = cfg?.contacts_callback_url || 'https://erp.cnhitree.com/api/v1/attendance/wecom-contacts-callback/'
  configDialog.value = true
}

async function saveConfig() {
  if (!canSeePay.value || !canWrite.value || configSaving.value) return
  configSaving.value = true
  try {
    const ids = configForm.nightly_push_user_ids_text
      .split(/[,，\s]+/)
      .map(s => s.trim())
      .filter(Boolean)
    await api.saveAttendanceWorkbenchConfig({
      default_base_salary: configForm.default_base_salary,
      default_full_attendance_bonus: configForm.default_full_attendance_bonus,
      auto_sync_employees: configForm.auto_sync_employees,
      nightly_push_enabled: configForm.nightly_push_enabled,
      nightly_push_user_ids: ids,
      sync_leave_to_wecom: configForm.sync_leave_to_wecom,
      ...(configForm.contacts_secret.trim() ? { contacts_secret: configForm.contacts_secret.trim() } : {}),
      ...(configForm.contacts_callback_token.trim() ? { contacts_callback_token: configForm.contacts_callback_token.trim() } : {}),
      ...(configForm.contacts_callback_aes_key.trim() ? { contacts_callback_aes_key: configForm.contacts_callback_aes_key.trim() } : {}),
    })
    ElMessage.success('已保存同步与推送配置')
    configDialog.value = false
    await loadMatrix()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    configSaving.value = false
  }
}

watch(month, () => {
  matrix.value = null
  syncReceipt.value = null
  cellDialog.value = false
})
watch([month, onlyAbnormal, includeEmpty, factoryOnly], () => {
  void loadMatrix()
})
watch(permitted, value => {
  if (value) {
    forbidden.value = false
    void loadMatrix()
  } else {
    controller?.abort()
    matrix.value = null
    syncReceipt.value = null
    cellDialog.value = false
    forbidden.value = true
  }
}, { immediate: true })

onPageReturn(() => { void loadMatrix() })
onBeforeUnmount(() => {
  disposed = true
  controller?.abort()
})
</script>

<template>
  <div class="wb-page erp-glass-list">
    <section class="wb-header erp-list-filter">
      <header class="wb-title-row">
        <div class="wb-title-left">
          <h1>考勤月表</h1>
          <ElRadioGroup v-if="permitted && !forbidden" v-model="viewMode" aria-label="考勤视图" class="wb-view-switch">
            <ElRadioButton value="monthly">月表视图</ElRadioButton>
            <ElRadioButton value="list">明细列表</ElRadioButton>
          </ElRadioGroup>
          <span v-if="matrix?.last_synced_at" class="wb-sync-time">
            最近同步：{{ shanghaiDateTime(matrix.last_synced_at) }}
          </span>
          <ElTag
            v-if="permitted && !forbidden && isPastMonth && matrix?.submission?.submitted"
            type="success"
            size="small"
          >
            已提交财务（{{ matrix.submission.submitted_by_name }} · {{ shanghaiDateTime(matrix.submission.submitted_at) }}）
          </ElTag>
          <ElTag
            v-else-if="permitted && !forbidden && isPastMonth && matrix"
            type="warning"
            size="small"
          >
            核对中（未提交财务）
          </ElTag>
          <span v-if="permitted && !forbidden" class="wb-legend" aria-label="考勤图例">
            <i class="lg-dot is-rest" />休
            <i class="lg-dot is-abnormal" />异常待处理
            <em class="lg-mark is-fine">扣</em><span v-if="canSeePay">扣款</span>
            <em class="lg-mark is-adv">支</em>预支
            <em class="lg-mark is-patch">补</em>补卡/处理
            <em class="lg-mark is-img">图</em>凭证
          </span>
        </div>
        <div v-if="permitted && !forbidden && summary" class="wb-stats">
          <div class="wb-stat">
            <span>员工</span>
            <strong>{{ summary.employee_count }}<em>人</em></strong>
          </div>
          <div class="wb-stat">
            <span>出勤</span>
            <strong>{{ summary.total_attendance_days }}<em>人天</em></strong>
          </div>
          <div class="wb-stat">
            <span>工时</span>
            <strong>{{ summary.total_hours }}<em>小时</em></strong>
          </div>
          <div class="wb-stat">
            <span>异常</span>
            <strong :class="{ 'is-danger': summary.abnormal_employees > 0 }">
              {{ summary.abnormal_employees }}<em>人</em>
            </strong>
          </div>
          <div v-if="canSeePay && summary.total_salary != null" class="wb-stat">
            <span>估算工资</span>
            <strong class="is-money">¥{{ formatMoney(summary.total_salary) }}</strong>
          </div>
        </div>
      </header>

      <div v-if="permitted && !forbidden" class="wb-toolbar erp-list-filters">
        <ElDatePicker
          v-model="month"
          type="month"
          format="YYYY 年 MM 月"
          value-format="YYYY-MM"
          :clearable="false"
          :editable="false"
          aria-label="考勤月份"
          :disabled="syncing"
          class="wb-month"
        />
        <ElInput
          v-model="keyword"
          clearable
          placeholder="姓名、部门或车间"
          class="wb-search"
          @keyup.enter="applySearch"
          @clear="applySearch"
        />
        <ElButton @click="applySearch">查询</ElButton>
        <ElButton @click="resetFilters">重置</ElButton>
        <ElCheckbox v-model="factoryOnly">仅工厂部门</ElCheckbox>
        <ElCheckbox v-model="onlyAbnormal">仅看异常</ElCheckbox>
        <ElCheckbox v-model="includeEmpty">含无打卡</ElCheckbox>

        <div class="wb-actions">
          <ElButton v-if="canWrite" @click="rosterDialog = true">在职/离职管理</ElButton>
          <ElButton @click="eventLogDialog = true">
            本月事件记录{{ monthlyEventRows.length ? ` (${monthlyEventRows.length})` : '' }}
          </ElButton>
          <ElButton v-if="canSchedule" @click="scheduleDialog = true">月度排班/节假日</ElButton>
          <ElButton v-if="canSeePay && canWrite" :disabled="loading || !matrix?.config" @click="openConfigDialog">同步与推送设置</ElButton>
          <ElButton :loading="exporting" :disabled="loading || !visibleEmployees.length" @click="exportExcel">导出 Excel</ElButton>
          <ElButton
            v-if="canWrite && isPastMonth && matrix?.has_data && !matrix.submission?.submitted"
            type="success"
            :loading="submittingMonth"
            :disabled="loading || syncing"
            @click="triggerMonthSubmission('SUBMIT')"
          >
            提交考勤给财务
          </ElButton>
          <ElButton
            v-else-if="canWrite && isPastMonth && matrix?.submission?.submitted"
            type="warning"
            plain
            :loading="submittingMonth"
            :disabled="loading || syncing"
            @click="triggerMonthSubmission('RECALL')"
          >
            撤回重核
          </ElButton>
          <ElButton v-if="canWrite" type="primary" :loading="syncing" :disabled="loading || !matrix" @click="triggerQuickSync">
            {{ syncing ? '同步中…' : syncEmployees ? '同步考勤和员工' : '同步考勤' }}
          </ElButton>
        </div>
      </div>

      <div v-if="syncReceipt" class="wb-receipt">
        <span>
          <strong>{{ syncReceipt.month }} 同步完成</strong>　考勤 {{ syncReceipt.scanned_members }} 人、原始打卡
          {{ syncReceipt.raw_count }} 条
          <template v-if="syncReceipt.employee_sync">
            ；企微员工 {{ syncReceipt.employee_sync.total_directory_members }} 人（自动新建 ERP 员工
            <strong>{{ syncReceipt.employee_sync.created_employees }}</strong> 人，更新绑定
            {{ syncReceipt.employee_sync.updated_bindings }} 人）
          </template>
        </span>
        <ElButton link type="primary" @click="syncReceipt = null">关闭</ElButton>
      </div>
    </section>

    <p v-if="!permitted || forbidden" class="wb-error erp-list-surface">
      当前账号无权查看考勤，请联系管理员核对考勤权限与员工状态。
    </p>

    <EmployeeDirectoryLayout v-else v-model="department" :options="departmentOptions">
      <section class="wb-body erp-list-data">
        <div v-if="loading" class="wb-empty">正在加载 {{ month }} 考勤月表…</div>
        <div v-else-if="errorMessage" role="alert" class="wb-empty wb-error">
          {{ errorMessage }} <ElButton link type="primary" @click="loadMatrix">重新加载</ElButton>
        </div>

        <!-- 默认月表矩阵视图 -->
        <div v-else-if="viewMode === 'monthly'" class="att-matrix-wrap">
          <table v-if="visibleEmployees.length" class="att-matrix" :class="{ 'with-pay': canSeePay }"
            :style="{ '--day-count': dayColumns.length }" aria-label="员工考勤月表">
            <thead>
              <tr>
                <th class="col-name sticky-left">姓名</th>
                <th
                  v-for="d in dayColumns"
                  :key="d.ymd"
                  class="col-day"
                  :class="{ 'is-rest': d.isRest }"
                >
                  <div class="day-num">{{ d.day }}</div>
                  <div class="day-wk">{{ d.weekday }}</div>
                </th>
                <th class="col-total sticky-right-2">出勤汇总</th>
                <th v-if="canSeePay" class="col-salary sticky-right" title="点击金额查看明细或调整工资">估算工资（元）</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="emp in visibleEmployees" :key="emp.user_id">
                <td class="col-name sticky-left" :title="emp.name">
                  <div class="emp-name">
                    {{ emp.name }}
                    <span v-if="emp.pay_type === 'PIECE'" class="tag-piece">纯计件</span>
                  </div>
                </td>
                <td
                  v-for="d in dayColumns"
                  :key="d.ymd"
                  class="col-day is-clickable"
                  :class="{
                    'is-rest': isEmpRestDay(emp, d.ymd, d.isRest),
                    'has-override': emp.cells[d.ymd]?.has_override,
                    'is-abnormal-cell': emp.cells[d.ymd]?.is_abnormal,
                  }"
                  :title="cellTooltip(emp, d.ymd, emp.cells[d.ymd], isEmpRestDay(emp, d.ymd, d.isRest))"
                  @click="openCellDialog(emp, d.ymd)"
                >
                  <template v-if="emp.cells[d.ymd]">
                    <div v-if="cellCornerMarks(emp.cells[d.ymd]).length" class="cell-corner-marks" aria-hidden="true">
                      <span
                        v-for="m in cellCornerMarks(emp.cells[d.ymd])"
                        :key="m.key"
                        class="corner-mark"
                        :class="m.cls"
                      >
                        {{ m.text }}
                      </span>
                    </div>
                    <div
                      v-if="emp.cells[d.ymd].label"
                      class="cell-badge"
                      :class="{
                        'is-warn': emp.cells[d.ymd].is_abnormal,
                        'is-rest-badge': emp.cells[d.ymd].override_status === 'REST',
                      }"
                    >
                      {{ emp.cells[d.ymd].label }}
                    </div>
                    <div
                      v-else-if="isEmpRestDay(emp, d.ymd, d.isRest) && !(emp.cells[d.ymd].in_time || emp.cells[d.ymd].out_time)"
                      class="cell-badge is-rest-badge"
                    >
                      休
                    </div>
                    <div v-if="emp.cells[d.ymd].in_time || emp.cells[d.ymd].out_time" class="punch-pair">
                      <div
                        class="punch-line"
                        :class="emp.cells[d.ymd].in_warn ? 'is-warn' : emp.cells[d.ymd].in_time ? 'is-in' : 'is-empty'"
                      >
                        {{ emp.cells[d.ymd].in_time || '—' }}
                      </div>
                      <div
                        class="punch-line"
                        :class="emp.cells[d.ymd].out_warn ? 'is-warn' : emp.cells[d.ymd].out_time ? 'is-out' : 'is-empty'"
                      >
                        {{ emp.cells[d.ymd].out_time || '—' }}
                      </div>
                    </div>
                  </template>
                  <span v-else-if="isEmpRestDay(emp, d.ymd, d.isRest)" class="cell-badge is-rest-badge">休</span>
                  <span v-else class="punch-none">—</span>
                </td>
                <td class="col-total sticky-right-2">
                  <template v-if="emp.pay_type === 'PIECE' && emp.attendance_days === 0">
                    <div class="total-piece">纯计件</div>
                    <div class="total-hours">免打卡</div>
                  </template>
                  <template v-else>
                    <div class="total-days">
                      {{ emp.attendance_days }}<span v-if="emp.salary?.required_days" class="total-req">/{{ emp.salary.required_days }}</span> 天
                    </div>
                    <div v-if="(emp.overtime_hours ?? 0) > 0" class="total-ot">
                      加班 {{ emp.overtime_hours }}h
                    </div>
                    <div v-if="emp.missing_count || emp.late_count || emp.early_count || (!canSeePay && ((emp.daily_fine_total ?? 0) > 0 || (emp.daily_advance_total ?? 0) > 0))" class="total-warns">
                      <span v-if="emp.missing_count" class="tag-deduct">缺{{ emp.missing_count }}</span>
                      <span v-if="emp.late_count" class="tag-deduct">迟{{ emp.late_count }}</span>
                      <span v-if="emp.early_count" class="tag-deduct">早{{ emp.early_count }}</span>
                      <span v-if="!canSeePay && (emp.daily_fine_total ?? 0) > 0" class="tag-deduct">罚¥{{ emp.daily_fine_total }}</span>
                      <span v-if="!canSeePay && (emp.daily_advance_total ?? 0) > 0" class="tag-bonus">支¥{{ emp.daily_advance_total }}</span>
                    </div>
                  </template>
                </td>
                <td v-if="canSeePay && emp.salary" class="col-salary sticky-right" @click="openSalaryDialog(emp)">
                  <div v-if="emp.salary.salary_configured === false" class="salary-trigger">
                    <div class="salary-unset">未设底薪</div>
                    <div class="salary-tags">
                      <span v-if="(emp.daily_fine_total ?? 0) > 0" class="tag-deduct">
                        罚¥{{ emp.daily_fine_total }}
                      </span>
                      <span v-if="(emp.daily_advance_total ?? 0) > 0" class="tag-bonus">
                        支¥{{ emp.daily_advance_total }}
                      </span>
                      <span v-if="!((emp.daily_fine_total ?? 0) > 0 || (emp.daily_advance_total ?? 0) > 0)" class="tag-unset">点此设置</span>
                    </div>
                  </div>
                  <div v-else class="salary-trigger">
                    <div class="salary-amount" :class="{ 'has-deduct': emp.salary.deduct_amount > 0 }">
                      ¥{{ formatMoney(emp.salary.final_salary) }}
                    </div>
                    <div class="salary-tags">
                      <span v-if="emp.salary.full_attendance_bonus > 0" class="tag-full">
                        全勤+{{ emp.salary.full_attendance_bonus }}
                      </span>
                      <span v-if="emp.salary.deduct_days > 0" class="tag-deduct">
                        扣{{ emp.salary.deduct_days }}天
                      </span>
                      <span v-if="(emp.daily_fine_total ?? 0) > 0" class="tag-deduct">
                        罚¥{{ emp.daily_fine_total }}
                      </span>
                      <span v-if="(emp.daily_advance_total ?? 0) > 0" class="tag-bonus">
                        支¥{{ emp.daily_advance_total }}
                      </span>
                      <span v-if="emp.salary.bonus !== 0" class="tag-bonus">
                        {{ emp.salary.bonus > 0 ? '+' : '' }}奖{{ emp.salary.bonus }}
                      </span>
                    </div>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
          <div v-else-if="hasFilters" class="wb-empty">
            {{ departmentLabel }}没有符合条件的考勤记录。<ElButton link type="primary" @click="resetFilters">清空筛选</ElButton>
          </div>
          <div v-else class="wb-empty">
            <p>{{ month }} 暂无考勤记录。</p>
            <div v-if="matrix?.available_months?.length" class="wb-available-months">
              <span>已有考勤记录</span>
              <ElButton
                v-for="m in matrix.available_months"
                :key="m"
                size="small"
                type="primary"
                plain
                @click="month = m"
              >
                查看 {{ m }}
              </ElButton>
            </div>
          </div>
        </div>

        <!-- 明细列表视图 -->
        <div v-else class="att-matrix-wrap">
          <table v-if="detailRows.length" class="detail-table">
            <thead>
              <tr>
                <th>姓名</th>
                <th>日期</th>
                <th>上班打卡</th>
                <th>下班打卡</th>
                <th>工时</th>
                <th>状态 / 备注</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in detailRows" :key="`${item.emp.user_id}-${item.date}`">
                <td><strong>{{ item.emp.name }}</strong></td>
                <td>{{ item.date }}</td>
                <td :class="{ 'txt-red': item.cell.in_warn }">{{ item.cell.in_time || '—' }}</td>
                <td :class="{ 'txt-red': item.cell.out_warn }">{{ item.cell.out_time || '—' }}</td>
                <td>{{ item.cell.hours > 0 ? `${item.cell.hours}h` : '—' }}</td>
                <td>
                  <span v-if="item.cell.label" class="cell-badge" :class="{ 'is-warn': item.cell.is_abnormal }">
                    {{ item.cell.label }}
                  </span>
                  <span v-if="(item.cell.fine_amount ?? 0) > 0" class="cell-fine-tag">
                    -¥{{ item.cell.fine_amount }}
                  </span>
                  <span v-if="(item.cell.attachment_count ?? 0) > 0" class="cell-img-tag">
                    图{{ item.cell.attachment_count }}
                  </span>
                  <span v-if="item.cell.override?.fine_reason || item.cell.override?.remark" class="detail-remark">
                    {{ item.cell.override.fine_reason || item.cell.override.remark }}
                  </span>
                  <span v-else-if="item.cell.daily_summary?.exceptions?.length" class="txt-red">
                    {{ item.cell.daily_summary.exceptions.join('、') }}
                  </span>
                </td>
                <td>
                  <ElButton link type="primary" @click="openCellDialog(item.emp, item.date)">
                    {{ canWrite ? '核对 / 补录' : '查看' }}
                  </ElButton>
                </td>
              </tr>
            </tbody>
          </table>
          <div v-else class="wb-empty">{{ departmentLabel || '当前筛选条件下' }}暂无明细记录。</div>
        </div>
      </section>
    </EmployeeDirectoryLayout>

    <!-- 点击日期格子：核对与人工补录弹窗 -->
    <AppWindowDialog
      v-model="cellDialog"
      :title="`${activeCellEmp?.name || ''} · ${cellForm.work_date} ${canWrite ? '当日事件与考勤处理' : '当日考勤与事件记录'}`"
      :width="520"
      height="auto"
    >
      <div class="cell-dialog-body">
        <div class="raw-box">
          <div class="raw-box-title">企业微信原始记录（只读留底）</div>
          <div v-if="activeCell?.raw_punches?.length" class="raw-list">
            <div v-for="(p, idx) in activeCell.raw_punches" :key="idx" class="raw-item">
              <span>{{ p.time }} · {{ p.type || '打卡' }}</span>
              <span v-if="p.exceptions.length" class="txt-red">{{ p.exceptions.join('、') }}</span>
              <span v-else class="txt-green">正常</span>
            </div>
          </div>
          <div v-else class="txt-muted">当日暂无企业微信原始打卡流水</div>
          <div v-if="activeCell?.daily_summary?.exceptions?.length" class="raw-exc">
            日报异常：{{ activeCell.daily_summary.exceptions.join('、') }}
          </div>
        </div>

        <ElForm v-if="canWrite" label-width="88px" size="small" class="override-form">
          <ElFormItem label="状态修正">
            <ElSelect v-model="cellForm.status_override" style="width: 100%">
              <ElOption label="自动（按打卡判定）" value="" />
              <ElOption label="正常出勤" value="NORMAL" />
              <ElOption label="外勤 / 出差" value="OUTSIDE" />
              <ElOption label="免扣 / 已核准" value="EXEMPT" />
              <ElOption label="休息 / 轮休" value="REST" />
              <ElOption label="请假" value="LEAVE" />
              <ElOption label="半天请假" value="HALF_LEAVE" />
              <ElOption label="缺勤" value="ABSENT" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="补录上班">
            <ElInput v-model="cellForm.punch_in" placeholder="HH:MM，例如 08:00（留空则沿用原打卡）" />
          </ElFormItem>
          <ElFormItem label="补录下班">
            <ElInput v-model="cellForm.punch_out" placeholder="HH:MM，例如 17:30（留空则沿用原打卡）" />
          </ElFormItem>
          <ElFormItem label="出勤工时">
            <ElInputNumber v-model="cellForm.work_hours" :min="0" :max="24" :step="0.5" :precision="2" />
            <span class="unit-hint">小时（留空自动算）</span>
          </ElFormItem>
          <ElFormItem label="当日扣款">
            <ElInputNumber v-model="cellForm.fine_amount" :min="0" :max="100000" :step="10" :precision="2" />
            <span class="unit-hint">元（按当日事件记账，月底自动汇总到工资表）</span>
          </ElFormItem>
          <ElFormItem label="事件说明">
            <ElInput
              v-model="cellForm.fine_reason"
              type="textarea"
              :rows="2"
              maxlength="500"
              placeholder="记录当日发生了什么事（如：未穿工服罚款、品质返工扣款、忘打卡已核实）"
            />
          </ElFormItem>
          <ElFormItem label="当日预支">
            <ElInputNumber v-model="cellForm.advance_amount" :min="0" :max="100000" :step="100" :precision="2" />
            <span class="unit-hint">元（按日登记借支，月底自动汇总到工资表「预支」）</span>
          </ElFormItem>
          <ElFormItem label="预支说明">
            <ElInput
              v-model="cellForm.advance_reason"
              maxlength="500"
              placeholder="例如：微信转账预支、借条留底（可在下方直接上传借条/转账截图）"
            />
          </ElFormItem>
          <ElFormItem label="现场/凭证图">
            <div class="cell-att-box">
              <div class="cell-att-actions">
                <input
                  ref="cellFileInput"
                  type="file"
                  accept="image/jpeg,image/png,image/gif,image/webp"
                  multiple
                  class="sr-only-input"
                  @change="onAttachmentFilesChange"
                />
                <ElButton
                  size="small"
                  :loading="cellUploading"
                  :disabled="cellAttachments.length >= 5"
                  @click="triggerAttachmentPick"
                >
                  上传图片（{{ cellAttachments.length }}/5）
                </ElButton>
                <span class="unit-hint">支持 JPG/PNG/WebP，单张 ≤ 5MB，点击缩略图可放大</span>
              </div>
              <div v-if="cellAttachments.length" class="cell-att-grid">
                <div v-for="(att, idx) in cellAttachments" :key="att.id" class="cell-att-item">
                  <ElImage
                    :src="att.preview_url"
                    :preview-src-list="cellPreviewUrls"
                    :initial-index="idx"
                    preview-teleported
                    fit="cover"
                    class="cell-att-thumb"
                  />
                  <button
                    type="button"
                    class="cell-att-del"
                    :disabled="cellDeletingAttId === att.id"
                    title="删除图片"
                    @click="removeAttachment(att)"
                  >
                    ×
                  </button>
                </div>
              </div>
            </div>
          </ElFormItem>
          <ElFormItem label="内部备注">
            <ElInput v-model="cellForm.remark" type="textarea" :rows="2" maxlength="500" placeholder="可选补充备注" />
          </ElFormItem>
        </ElForm>
        <div v-else-if="cellForm.fine_amount > 0 || cellForm.advance_amount > 0 || cellForm.fine_reason || cellForm.advance_reason || cellAttachments.length || cellForm.remark" class="raw-box">
          <div class="raw-box-title">行政处理、扣款与预支记录</div>
          <div v-if="cellForm.fine_amount > 0" class="txt-red">当日扣款：¥{{ formatMoney(cellForm.fine_amount) }}</div>
          <div v-if="cellForm.fine_reason">扣款/事件说明：{{ cellForm.fine_reason }}</div>
          <div v-if="cellForm.advance_amount > 0" class="txt-blue">当日预支：¥{{ formatMoney(cellForm.advance_amount) }}</div>
          <div v-if="cellForm.advance_reason">预支说明：{{ cellForm.advance_reason }}</div>
          <div v-if="cellForm.remark">备注：{{ cellForm.remark }}</div>
          <div v-if="cellAttachments.length" class="cell-att-grid">
            <div v-for="(att, idx) in cellAttachments" :key="att.id" class="cell-att-item">
              <ElImage
                :src="att.preview_url"
                :preview-src-list="cellPreviewUrls"
                :initial-index="idx"
                preview-teleported
                fit="cover"
                class="cell-att-thumb"
              />
            </div>
          </div>
        </div>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <ElButton
            v-if="canWrite && activeCell?.has_override"
            type="danger"
            plain
            :loading="cellSaving"
            @click="saveCellOverride(true)"
          >
            恢复默认
          </ElButton>
          <div class="footer-right">
            <ElButton @click="cellDialog = false">关闭</ElButton>
            <ElButton v-if="canWrite" type="primary" :loading="cellSaving" @click="saveCellOverride(false)">
              保存修正
            </ElButton>
          </div>
        </div>
      </template>
    </AppWindowDialog>

    <!-- 推送与自动同步配置弹窗 -->
    <AppWindowDialog v-if="canSeePay && canWrite" v-model="configDialog" title="同步与每晚推送设置" :width="500" height="auto">
      <ElForm label-width="120px" size="small">
        <ElFormItem label="默认全勤奖">
          <ElInputNumber v-model="configForm.default_full_attendance_bonus" :min="0" :step="50" :precision="2" />
          <span class="unit-hint">元/月（基础工资请在「薪资档案」按人设置）</span>
        </ElFormItem>
        <ElFormItem label="同步时自动建员工">
          <ElSwitch v-model="configForm.auto_sync_employees" />
          <span class="unit-hint">发现企微新成员自动建 ERP 员工档案（不开登录账号）</span>
        </ElFormItem>
        <ElFormItem label="离职同步禁用企微">
          <ElSwitch v-model="configForm.sync_leave_to_wecom" />
          <span class="unit-hint">ERP 办理离职时自动禁用企业微信账号</span>
        </ElFormItem>
        <ElFormItem label="通讯录同步Secret">
          <ElInput
            v-model="configForm.contacts_secret"
            type="password"
            show-password
            :placeholder="configForm.has_contacts_secret ? '已加密保存（留空不修改）' : '填企业微信「管理工具 → 通讯录同步」Secret'"
          />
        </ElFormItem>
        <ElFormItem label="接收事件服务器URL">
          <ElInput :model-value="configForm.contacts_callback_url" readonly />
        </ElFormItem>
        <ElFormItem label="接收事件 Token">
          <ElInput
            v-model="configForm.contacts_callback_token"
            type="password"
            show-password
            :placeholder="configForm.has_contacts_callback_token ? '已加密保存（留空不修改）' : '填企业微信接收事件服务器里的 Token'"
          />
        </ElFormItem>
        <ElFormItem label="EncodingAESKey">
          <ElInput
            v-model="configForm.contacts_callback_aes_key"
            type="password"
            show-password
            :placeholder="configForm.has_contacts_callback_aes_key ? '已加密保存（留空不修改）' : '填企业微信接收事件服务器里的 43 位 EncodingAESKey'"
          />
        </ElFormItem>
        <ElFormItem label="开启每晚日报推送">
          <ElSwitch v-model="configForm.nightly_push_enabled" />
          <span class="unit-hint">需启用定时任务，日报不含工资</span>
        </ElFormItem>
        <ElFormItem label="企微接收人账号">
          <ElInput
            v-model="configForm.nightly_push_user_ids_text"
            placeholder="多个企业微信 userid 用逗号隔开，例如 zhangsan, lisi"
          />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="configDialog = false">取消</ElButton>
        <ElButton type="primary" :loading="configSaving" @click="saveConfig">保存设置</ElButton>
      </template>
    </AppWindowDialog>

    <AttendanceRuleScheduleDialog v-model="scheduleDialog" :month="month" @saved="loadMatrix" />
    <AttendanceEmploymentRosterDialog v-model="rosterDialog" @saved="loadMatrix" />

    <!-- 本月每日事件、扣款与预支记录汇总弹窗 -->
    <AppWindowDialog
      v-model="eventLogDialog"
      :title="`${matrix?.month || month} 每日事件、扣款与预支记录（共 ${monthlyEventRows.length} 条）`"
      :width="900"
      height="auto"
    >
      <div class="ev-wrap">
        <table v-if="monthlyEventRows.length" class="ev-table">
          <thead>
            <tr>
              <th style="width: 100px">日期</th>
              <th style="width: 90px">姓名</th>
              <th style="width: 90px; text-align: right">当日扣款</th>
              <th style="width: 90px; text-align: right">当日预支</th>
              <th>事件 / 预支说明</th>
              <th style="width: 140px">凭证图片</th>
              <th style="width: 66px; text-align: center">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="ev in monthlyEventRows" :key="`${ev.emp.user_id}-${ev.date}`">
              <td>{{ ev.date }}</td>
              <td><strong>{{ ev.emp.name }}</strong></td>
              <td style="text-align: right">
                <strong v-if="ev.fineAmount > 0" class="txt-red">-¥{{ formatMoney(ev.fineAmount) }}</strong>
                <span v-else class="txt-muted">—</span>
              </td>
              <td style="text-align: right">
                <strong v-if="ev.advanceAmount > 0" class="txt-blue">¥{{ formatMoney(ev.advanceAmount) }}</strong>
                <span v-else class="txt-muted">—</span>
              </td>
              <td>{{ ev.reason || '—' }}</td>
              <td>
                <div v-if="ev.attachments.length" class="ev-thumbs">
                  <ElImage
                    v-for="(att, idx) in ev.attachments"
                    :key="att.id"
                    :src="att.preview_url"
                    :preview-src-list="ev.attachments.map(a => a.preview_url)"
                    :initial-index="idx"
                    preview-teleported
                    fit="cover"
                    class="ev-thumb"
                  />
                </div>
                <span v-else class="txt-muted">—</span>
              </td>
              <td style="text-align: center">
                <ElButton
                  link
                  type="primary"
                  size="small"
                  @click="eventLogDialog = false; openCellDialog(ev.emp, ev.date)"
                >
                  {{ canWrite ? '编辑' : '查看' }}
                </ElButton>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else class="wb-empty">本月暂无每日事件或扣款记录。点击考勤月表中任意一天即可登记。</div>
      </div>
      <template #footer>
        <ElButton @click="eventLogDialog = false">关闭</ElButton>
      </template>
    </AppWindowDialog>

    <!-- 单例估算工资明细与调薪弹窗（避免每行挂载 Popover 拖慢表格渲染） -->
    <AppWindowDialog
      v-model="salaryDialogOpen"
      :title="`${salaryDialogEmp?.name || ''} · ${matrix?.month || month} 工资明细`"
      :width="410"
      height="auto"
    >
      <div v-if="salaryDialogEmp?.salary" class="salary-pop">
        <div class="pop-row">
          <span>基础工资（应出勤 {{ salaryDialogEmp.salary.required_days }} 天）</span>
          <b>¥{{ formatMoney(salaryDialogEmp.salary.base_salary) }}</b>
        </div>
        <div class="pop-row">
          <span>全勤奖</span>
          <b :class="salaryDialogEmp.salary.full_attendance_bonus > 0 ? 'txt-green' : 'txt-muted'">
            +¥{{ formatMoney(salaryDialogEmp.salary.full_attendance_bonus) }}
          </b>
        </div>
        <div class="pop-row">
          <span>
            考勤扣款
            <template v-if="salaryDialogEmp.salary.deduct_days > 0">
              （扣 {{ salaryDialogEmp.salary.deduct_days }} 天）
            </template>
          </span>
          <b :class="salaryDialogEmp.salary.deduct_amount > 0 ? 'txt-red' : 'txt-muted'">
            -¥{{ formatMoney(salaryDialogEmp.salary.deduct_amount) }}
          </b>
        </div>
        <div class="pop-row">
          <span>当月罚款累计</span>
          <b :class="(salaryDialogEmp.salary.daily_fine_total ?? 0) > 0 ? 'txt-red' : 'txt-muted'">
            -¥{{ formatMoney(salaryDialogEmp.salary.daily_fine_total ?? 0) }}
          </b>
        </div>
        <div v-if="salaryDialogEmp.salary.daily_fines?.length" class="pop-sub-list">
          <div v-for="df in salaryDialogEmp.salary.daily_fines" :key="`f-${df.date}`" class="pop-sub-item">
            <span>{{ df.date.slice(5) }} {{ df.reason || '当日扣款' }}</span>
            <span class="txt-red">-¥{{ formatMoney(df.amount) }}</span>
          </div>
        </div>
        <div class="pop-row">
          <span>当月预支累计</span>
          <b :class="(salaryDialogEmp.salary.daily_advance_total ?? 0) > 0 ? 'txt-blue' : 'txt-muted'">
            -¥{{ formatMoney(salaryDialogEmp.salary.daily_advance_total ?? 0) }}
          </b>
        </div>
        <div v-if="salaryDialogEmp.salary.daily_advances?.length" class="pop-sub-list">
          <div v-for="da in salaryDialogEmp.salary.daily_advances" :key="`a-${da.date}`" class="pop-sub-item">
            <span>{{ da.date.slice(5) }} {{ da.reason || '当日预支' }}</span>
            <span class="txt-blue">-¥{{ formatMoney(da.amount) }}</span>
          </div>
        </div>
        <div class="pop-row">
          <span>奖金</span>
          <b :class="salaryDialogEmp.salary.bonus !== 0 ? 'txt-blue' : 'txt-muted'">
            {{ salaryDialogEmp.salary.bonus >= 0 ? '+' : '' }}¥{{ formatMoney(salaryDialogEmp.salary.bonus) }}
          </b>
        </div>
        <div class="pop-divider" />
        <div class="pop-row pop-final">
          <span>合计估算工资</span>
          <b>¥{{ formatMoney(salaryDialogEmp.salary.final_salary) }}</b>
        </div>
        <div class="pop-note">修改计薪方式（纯计件免打卡不计旷工）、底薪、个人社保将自动双向同步至「薪资档案」。</div>
        <div v-if="canWrite" class="pop-edit-grid">
          <label>
            <span>计薪：</span>
            <ElSelect v-model="payTypeDrafts[salaryDialogEmp.user_id]" size="small" style="width: 100%">
              <ElOption label="计时" value="HOURLY" />
              <ElOption label="纯计件（免打卡）" value="PIECE" />
              <ElOption label="计时+计件" value="MIXED" />
            </ElSelect>
          </label>
          <label>
            <span>底薪：</span>
            <ElInputNumber
              v-model="baseSalaryDrafts[salaryDialogEmp.user_id]"
              size="small"
              :step="100"
              :min="0"
              :precision="2"
              controls-position="right"
            />
          </label>
          <label>
            <span>社保：</span>
            <ElInputNumber
              v-model="socialSecurityDrafts[salaryDialogEmp.user_id]"
              size="small"
              :step="50"
              :min="0"
              :precision="2"
              controls-position="right"
            />
          </label>
          <label>
            <span>奖金：</span>
            <ElInputNumber
              v-model="bonusDrafts[salaryDialogEmp.user_id]"
              size="small"
              :step="50"
              :precision="2"
              controls-position="right"
            />
          </label>
          <ElButton
            type="primary"
            size="small"
            :loading="savingSalaryUser === salaryDialogEmp.user_id"
            @click="saveSalary(salaryDialogEmp).then(() => { salaryDialogOpen = false })"
          >
            保存并同步员工档案
          </ElButton>
        </div>
      </div>
    </AppWindowDialog>
  </div>
</template>

<style scoped lang="scss">
.wb-page.erp-glass-list {
  flex: 1; width: 100%; overflow: hidden; font-size: 13px;
}
.wb-page * { box-sizing: border-box; }
.wb-header.erp-list-filter { padding: 10px 16px; }
.wb-title-row, .wb-title-left, .wb-stats, .wb-actions {
  display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px;
}
.wb-title-row { justify-content: space-between; }
.wb-title-left h1 {
  margin: 0; font-size: 34px; line-height: 44px; font-weight: 700; white-space: nowrap;
}
.wb-sync-time { font-size: 12px; color: var(--erp-color-text-secondary); }
.wb-legend {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--erp-color-text-secondary);
}
.lg-dot {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 3px;
  margin-left: 4px;
  border: 1px solid rgba(15, 23, 42, 0.14);
}
.lg-dot.is-rest { background: rgba(22, 163, 74, 0.18); border-color: rgba(22, 163, 74, 0.45); }
.lg-dot.is-abnormal { background: rgba(250, 204, 21, 0.28); border-color: rgba(217, 119, 6, 0.45); }
.lg-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  margin-left: 4px;
  border-radius: 3px;
  font-style: normal;
  font-size: 9px;
  font-weight: 700;
  line-height: 1;
}
.lg-mark.is-fine, .corner-mark.is-fine { background: #dc2626; color: #fff; }
.lg-mark.is-adv, .corner-mark.is-adv { background: #2563eb; color: #fff; }
.lg-mark.is-patch, .corner-mark.is-patch { background: #ea580c; color: #fff; }
.lg-mark.is-img, .corner-mark.is-img { background: #64748b; color: #fff; }
.total-req { font-size: 11px; font-weight: 400; color: var(--erp-color-text-secondary); }
.wb-stats {
  gap: 6px 0; padding: 6px 0; border: 1px solid var(--erp-glass-border);
  border-radius: var(--erp-radius-control); background: var(--erp-glass-inner-background);
}
.wb-stat {
  display: flex; align-items: baseline; gap: 6px; padding: 0 12px;
  font-size: 12px; white-space: nowrap; color: var(--erp-color-text-secondary);
}
.wb-stat + .wb-stat { border-left: 1px solid var(--erp-color-border); }
.wb-stat strong {
  font-size: 17px; line-height: 22px; font-weight: 600; font-variant-numeric: tabular-nums;
  color: var(--erp-color-text-primary);
}
.wb-stat strong em { margin-left: 3px; font: normal 12px var(--erp-font-body); color: var(--erp-color-text-secondary); }
.wb-stat strong.is-danger { color: var(--erp-color-danger); }
.wb-stat strong.is-money { color: var(--erp-color-brand); }
.wb-toolbar.erp-list-filters { margin-top: 8px; gap: 8px; }
.wb-toolbar :deep(.el-date-editor.wb-month) { width: 150px; }
.wb-toolbar .wb-search { width: 180px; }
.wb-actions { gap: 8px; margin-left: auto; }
.wb-toolbar :deep(.el-button + .el-button) { margin-left: 0; }
.wb-toolbar :deep(.el-checkbox) { margin-right: 4px; }
.wb-toolbar :deep(.el-checkbox__label) { padding-left: 5px; font-size: 13px; }

.wb-receipt {
  margin-top: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--erp-color-success-soft);
  border: 1px solid var(--erp-color-border);
  color: var(--erp-color-success);
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.wb-error {
  margin: 8px 0 0;
  color: var(--erp-color-danger);
  font-size: 12px;
}

.wb-body.erp-list-data {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 12px 14px;
  overflow: hidden;
}

.wb-empty {
  padding: 48px 16px;
  text-align: center;
  color: var(--erp-color-text-secondary);
}

.wb-available-months {
  margin-top: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  flex-wrap: wrap;
}

.att-matrix-wrap {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  border: 1px solid var(--erp-table-frame-border);
  border-radius: var(--erp-radius-control);
  background: var(--erp-table-background);
}

.att-matrix {
  border-collapse: separate;
  border-spacing: 0;
  --name-width: 120px;
  --total-width: 92px;
  --pay-width: 0px;
  width: 100%;
  min-width: calc(var(--name-width) + var(--day-count) * 50px + var(--total-width) + var(--pay-width));
  table-layout: fixed;
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  line-height: 1.35;
}

.att-matrix.with-pay { --pay-width: 128px; }

.att-matrix th,
.att-matrix td {
  border-right: 1px solid var(--erp-table-border);
  border-bottom: 1px solid var(--erp-table-border);
  padding: 4px 2px;
  text-align: center;
  vertical-align: middle;
  background: var(--erp-table-background);
  color: var(--erp-table-text);
}

.att-matrix thead th {
  position: sticky;
  top: 0;
  z-index: 3;
  height: 42px;
  background: var(--erp-table-header-background);
  font-weight: 600;
  color: var(--erp-table-header-text);
}

.att-matrix .col-name {
  width: var(--name-width);
  padding: 6px 10px;
  text-align: left;
  white-space: nowrap;
}

.emp-name {
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 600;
  color: var(--erp-color-text-primary);
  display: flex;
  align-items: center;
  gap: 4px;
}

.tag-piece {
  font-size: 10px;
  font-weight: 500;
  color: #b45309;
  background: #fffbeb;
  border: 1px solid #fde68a;
  padding: 0 4px;
  border-radius: 3px;
  line-height: 15px;
  flex: none;
}

.total-piece {
  font-weight: 600;
  color: #b45309;
}

.total-ot {
  margin-top: 2px;
  display: inline-block;
  padding: 0 5px;
  border-radius: 3px;
  background: rgba(37, 99, 235, 0.12);
  color: #2563eb;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
}

.att-matrix .sticky-left {
  position: sticky;
  left: 0;
  z-index: 4;
  box-shadow: 2px 0 4px rgba(15, 23, 42, 0.05);
}

.att-matrix .sticky-right {
  position: sticky;
  right: 0;
  z-index: 4;
  box-shadow: -2px 0 4px rgba(15, 23, 42, 0.05);
}

.att-matrix .sticky-right-2 {
  position: sticky;
  right: var(--pay-width);
  z-index: 4;
  box-shadow: -2px 0 4px rgba(15, 23, 42, 0.04);
}

.att-matrix thead th.sticky-left,
.att-matrix thead th.sticky-right,
.att-matrix thead th.sticky-right-2 {
  z-index: 5;
}

.att-matrix .col-day { overflow-wrap: anywhere; }
.att-matrix tbody tr:hover td, .detail-table tbody tr:hover td { background: var(--erp-table-hover); }

.att-matrix .is-rest {
  background: rgba(22, 163, 74, 0.08);
}

.att-matrix thead th.is-rest {
  background: rgba(22, 163, 74, 0.13);
  color: #15803d;
}

.att-matrix td.is-clickable {
  cursor: pointer;
  position: relative;
}

.att-matrix td.is-clickable:hover {
  background: var(--erp-table-selected);
}

.att-matrix td.is-abnormal-cell {
  background: rgba(250, 204, 21, 0.22);
}

.att-matrix td.has-override {
  background: color-mix(in srgb, rgba(249, 115, 22, 0.05) 100%, var(--erp-table-background));
}

.cell-corner-marks {
  position: absolute;
  top: 2px;
  right: 2px;
  display: flex;
  align-items: center;
  gap: 2px;
  pointer-events: none;
  z-index: 1;
}

.corner-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 13px;
  height: 13px;
  border-radius: 3px;
  font-size: 9px;
  font-weight: 700;
  line-height: 1;
  letter-spacing: 0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.12);
}

.day-num {
  font-size: 13px;
  font-weight: 600;
}

.day-wk {
  font-size: 11px;
  font-weight: 400;
  color: var(--erp-color-text-secondary);
}

.punch-pair {
  display: flex;
  flex-direction: column;
  gap: 1px;
  align-items: center;
}

.punch-line {
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  white-space: nowrap;
}

.punch-line.is-in {
  color: var(--erp-color-success);
  font-weight: 500;
}

.punch-line.is-out {
  color: var(--erp-color-brand);
  font-weight: 500;
}

.punch-line.is-warn {
  color: var(--erp-color-danger);
  font-weight: 600;
}

.punch-line.is-empty,
.punch-none {
  color: color-mix(in srgb, var(--erp-color-text-muted) 55%, transparent);
}

.cell-badge {
  display: inline-block;
  padding: 0 4px;
  margin-bottom: 1px;
  border-radius: 3px;
  font-size: 11px;
  background: var(--erp-table-selected);
  color: var(--erp-color-brand);
}

.cell-badge.is-warn {
  background: var(--erp-color-danger-soft);
  color: var(--erp-color-danger);
}

.att-matrix .col-total {
  width: var(--total-width);
  padding: 5px 6px;
}

.total-days {
  font-weight: 600;
  color: var(--erp-color-text-primary);
}

.total-hours {
  font-size: 11px;
  color: var(--erp-color-text-secondary);
}

.total-warns {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 2px;
  margin-top: 2px;
}

.att-matrix .col-salary {
  width: var(--pay-width);
  padding: 5px 8px;
}

.salary-trigger {
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.salary-amount {
  font-weight: 700;
  font-size: 13px;
  color: var(--erp-color-brand);
  font-variant-numeric: tabular-nums;
}

.salary-amount.has-deduct {
  color: var(--erp-color-warning);
}

.salary-unset {
  font-size: 12px;
  font-weight: 500;
  color: #94a3b8;
}

.tag-unset {
  color: #64748b;
  background: #f1f5f9;
  padding: 0 5px;
  border-radius: 3px;
}

.salary-tags {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 3px;
  font-size: 11px;
}

.tag-full {
  color: var(--erp-color-success);
  background: var(--erp-color-success-soft);
  padding: 0 4px;
  border-radius: 3px;
}

.tag-deduct {
  color: var(--erp-color-danger);
  background: var(--erp-color-danger-soft);
  padding: 0 4px;
  border-radius: 3px;
}

.tag-bonus {
  color: var(--erp-color-brand);
  background: var(--erp-table-selected);
  padding: 0 4px;
  border-radius: 3px;
}

.salary-pop {
  font-size: 12px;
  line-height: 1.5;
}

.pop-title {
  font-weight: 600;
  font-size: 13px;
  margin-bottom: 8px;
  color: var(--erp-color-text-primary);
}

.pop-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  color: var(--erp-color-text-regular);
}

.pop-divider {
  border-top: 1px solid var(--erp-color-border);
  margin: 6px 0;
}

.pop-final {
  font-size: 13px;
  color: var(--erp-color-text-primary);
}

.pop-note {
  margin-top: 6px;
  font-size: 11px;
  color: var(--erp-color-text-secondary);
}

.pop-edit-grid {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--erp-color-border);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.pop-edit-grid label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: var(--erp-color-text-regular);
}

.detail-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12px;
}

.detail-table th,
.detail-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--erp-table-border);
  text-align: left;
  white-space: nowrap;
}

.detail-table th {
  position: sticky;
  top: 0;
  height: 42px;
  background: var(--erp-table-header-background);
  font-weight: 600;
  color: var(--erp-table-header-text);
}

.detail-remark {
  margin-left: 6px;
  color: var(--erp-color-text-regular);
}

.cell-dialog-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.raw-box {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--erp-color-surface);
  border: 1px solid var(--erp-color-border);
  font-size: 12px;
}

.raw-box-title {
  font-weight: 600;
  margin-bottom: 6px;
  color: var(--erp-color-text-primary);
}

.raw-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.raw-item {
  display: flex;
  justify-content: space-between;
}

.raw-exc {
  margin-top: 6px;
  color: var(--erp-color-danger);
}

.override-form {
  margin-top: 4px;
}

.unit-hint {
  margin-left: 8px;
  font-size: 11px;
  color: var(--erp-color-text-secondary);
}

.dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.footer-right {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

.txt-green { color: var(--erp-color-success); }
.txt-red { color: var(--erp-color-danger); }
.txt-blue { color: var(--erp-color-brand); }
.txt-muted { color: var(--erp-color-text-secondary); }

.cell-fine-row {
  display: flex;
  justify-content: center;
  gap: 2px;
  margin-top: 2px;
  line-height: 1;
}
.cell-badge.is-rest-badge {
  background: rgba(22, 163, 74, 0.14);
  color: #15803d;
  font-weight: 700;
}
.cell-fine-tag {
  padding: 1px 3px;
  border-radius: 3px;
  background: rgba(220, 38, 38, 0.14);
  color: var(--erp-color-danger);
  font-size: 10px;
  font-weight: 700;
}
.cell-adv-tag {
  padding: 1px 3px;
  border-radius: 3px;
  background: rgba(217, 119, 6, 0.16);
  color: #b45309;
  font-size: 10px;
  font-weight: 700;
}
.cell-img-tag {
  padding: 1px 3px;
  border-radius: 3px;
  background: rgba(37, 99, 235, 0.14);
  color: var(--erp-color-brand);
  font-size: 10px;
  font-weight: 600;
}
.sr-only-input { display: none; }
.cell-att-box { display: flex; flex-direction: column; gap: 8px; width: 100%; }
.cell-att-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.cell-att-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
.cell-att-item {
  position: relative;
  width: 64px;
  height: 64px;
  border-radius: 6px;
  overflow: hidden;
  border: 1px solid var(--erp-color-border-subtle);
}
.cell-att-thumb { width: 100%; height: 100%; display: block; cursor: zoom-in; }
.cell-att-del {
  position: absolute;
  top: 2px;
  right: 2px;
  width: 18px;
  height: 18px;
  border: 0;
  border-radius: 50%;
  background: rgba(15, 23, 42, 0.72);
  color: #fff;
  font-size: 12px;
  line-height: 18px;
  text-align: center;
  cursor: pointer;
  padding: 0;
}
.cell-att-del:hover { background: var(--erp-color-danger); }

.ev-wrap { max-height: 460px; overflow: auto; }
.ev-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.ev-table th, .ev-table td { padding: 8px 10px; border-bottom: 1px solid var(--erp-color-border-subtle); text-align: left; vertical-align: middle; }
.ev-table th { position: sticky; top: 0; background: var(--erp-color-surface-subtle, #f8fafc); font-weight: 600; z-index: 1; }
.ev-thumbs { display: flex; flex-wrap: wrap; gap: 4px; }
.ev-thumb { width: 34px; height: 34px; border-radius: 4px; cursor: zoom-in; border: 1px solid var(--erp-color-border-subtle); }
.pop-sub-list {
  margin: -2px 0 4px 10px;
  padding-left: 8px;
  border-left: 2px solid var(--erp-color-border-subtle);
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.pop-sub-item {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  color: var(--erp-color-text-secondary);
}

@media (max-width: 1440px) {
  .wb-title-left { gap: 10px; }
  .wb-stat { padding: 0 8px; }
  .wb-stat strong { font-size: 15px; }
  .wb-toolbar.erp-list-filters, .wb-actions { gap: 6px; }
  .wb-toolbar :deep(.el-date-editor.wb-month) { width: 136px; }
  .wb-toolbar .wb-search { width: 146px; }
  .wb-toolbar.erp-list-filters :deep(.el-button) { padding-inline: 9px; }
  .wb-toolbar.erp-list-filters :deep(.el-checkbox) { margin-right: 0; gap: 0; }
}
@media (max-width: 980px), (max-height: 600px) {
  .wb-header.erp-list-filter { padding: 8px 12px; max-height: 48%; overflow: auto; }
  .wb-title-left h1 { font-size: 26px; line-height: 34px; }
  .wb-body.erp-list-data { padding: 8px; }
}
@media (max-width: 680px) {
  .wb-actions { margin-left: 0; }
  .att-matrix tbody .sticky-right, .att-matrix tbody .sticky-right-2 { position: static; }
  .att-matrix thead .sticky-right, .att-matrix thead .sticky-right-2 { right: auto; z-index: 3; }
}
</style>
