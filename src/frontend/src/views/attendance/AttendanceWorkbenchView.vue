<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import {
  ElButton,
  ElCheckbox,
  ElDatePicker,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElPopover,
  ElRadioButton,
  ElRadioGroup,
  ElSelect,
  ElSwitch,
} from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { onPageReturn } from '@/composables/usePageActive'
import { useAuthStore } from '@/stores/auth'
import * as api from '@/api/attendance'
import type {
  QuickSyncResult,
  WorkbenchConfig,
  WorkbenchDayCell,
  WorkbenchEmployeeRow,
  WorkbenchMatrixData,
} from '@/types/attendance'
import AttendanceScheduleDialog from './AttendanceScheduleDialog.vue'
import { currentMonth, departmentOptions, shanghaiDateTime, validMonth } from './attendancePresentation'

const auth = useAuthStore()
const permitted = computed(() => auth.hasPermission('attendance.view_attendance'))
const canWrite = computed(() => permitted.value && auth.hasPermission('attendance.sync_attendance'))
const canSchedule = computed(() => permitted.value && auth.hasPermission('attendance.manage_schedule'))
const canSeePay = computed(() => permitted.value && !forbidden.value && !!auth.user?.is_superuser)

const forbidden = ref(false)
const viewMode = ref<'monthly' | 'list'>('monthly')
const month = ref(currentMonth())
const department = ref('')
const keyword = ref('')
const appliedSearch = ref('')
const onlyAbnormal = ref(false)
const includeEmpty = ref(false)

const matrix = ref<WorkbenchMatrixData | null>(null)
const loading = ref(false)
const errorMessage = ref('')
const syncing = ref(false)
const exporting = ref(false)
const syncReceipt = ref<QuickSyncResult | null>(null)
const scheduleDialog = ref(false)
const syncEmployees = computed(() => canWrite.value && !!matrix.value?.can_sync_employees)
const hasFilters = computed(() => !!(department.value || appliedSearch.value || onlyAbnormal.value))
const query = computed(() => ({
  month: month.value,
  ...(department.value ? { department: department.value } : {}),
  ...(appliedSearch.value ? { search: appliedSearch.value } : {}),
  ...(onlyAbnormal.value ? { only_abnormal: true } : {}),
  ...(includeEmpty.value ? { include_empty: true } : {}),
}))

// 工资弹窗草稿（基础工资 + 奖金）
const bonusDrafts = ref<Record<string, number>>({})
const baseSalaryDrafts = ref<Record<string, number>>({})
const savingSalaryUser = ref<string | null>(null)

// 单格修正/补录弹窗
const cellDialog = ref(false)
const cellSaving = ref(false)
const activeCellEmp = ref<WorkbenchEmployeeRow | null>(null)
const activeCell = ref<WorkbenchDayCell | null>(null)
const cellForm = reactive({
  user_id: '',
  work_date: '',
  punch_in: '',
  punch_out: '',
  work_hours: null as number | null,
  status_override: '',
  remark: '',
})

// 工作台配置弹窗（默认底薪/全勤奖/每晚推送人）
const configDialog = ref(false)
const configSaving = ref(false)
const configForm = reactive({
  default_base_salary: 3000,
  default_full_attendance_bonus: 100,
  auto_sync_employees: true,
  nightly_push_enabled: true,
  nightly_push_user_ids_text: '',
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

const departmentList = computed(() => departmentOptions(matrix.value?.departments ?? []))

const detailRows = computed(() => {
  const rows: { emp: WorkbenchEmployeeRow; date: string; cell: WorkbenchDayCell }[] = []
  for (const emp of matrix.value?.employees ?? []) {
    const dates = Object.keys(emp.cells).sort().reverse()
    for (const d of dates) {
      const cell = emp.cells[d]
      if (cell) rows.push({ emp, date: d, cell })
    }
  }
  return rows
})

let requestSeq = 0
let controller: AbortController | undefined
let disposed = false

function formatMoney(v?: number | null) {
  return Number(v ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function cellTooltip(emp: WorkbenchEmployeeRow, ymd: string, cell?: WorkbenchDayCell): string {
  if (!cell) return `${ymd} · ${emp.name} · ${canWrite.value ? '点击补录考勤' : '暂无记录'}`
  const parts: string[] = [ymd, emp.name]
  if (cell.label) parts.push(`[${cell.label}]`)
  if (cell.in_time || cell.out_time) parts.push(`上班 ${cell.in_time || '—'} / 下班 ${cell.out_time || '—'}`)
  if (cell.hours > 0) parts.push(`${cell.hours}小时`)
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
    const bDrafts: Record<string, number> = {}
    const sDrafts: Record<string, number> = {}
    for (const emp of data.employees) {
      if (!emp.salary || !canSeePay.value) continue
      bDrafts[emp.user_id] = emp.salary.bonus
      sDrafts[emp.user_id] = emp.salary.base_salary
    }
    bonusDrafts.value = bDrafts
    baseSalaryDrafts.value = sDrafts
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
  const willReload = !!(department.value || onlyAbnormal.value || includeEmpty.value)
  department.value = ''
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

async function exportExcel() {
  if (exporting.value || loading.value || matrix.value?.month !== month.value) return
  const params = query.value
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
  cellForm.remark = cell?.override?.remark ?? ''
  cellDialog.value = true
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
      remark: cellForm.remark.trim(),
      clear,
    })
    ElMessage.success(clear ? '已恢复为企微原始记录' : '已保存考勤修正')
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
    })
    ElMessage.success(`已保存 ${emp.name} 的本月工资设置`)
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
  configForm.default_base_salary = cfg?.default_base_salary ?? 3000
  configForm.default_full_attendance_bonus = cfg?.default_full_attendance_bonus ?? 100
  configForm.auto_sync_employees = cfg?.auto_sync_employees ?? true
  configForm.nightly_push_enabled = cfg?.nightly_push_enabled ?? true
  configForm.nightly_push_user_ids_text = (cfg?.nightly_push_user_ids ?? []).join(', ')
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
    })
    ElMessage.success('已保存考勤月表与推送配置')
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
watch([month, department, onlyAbnormal, includeEmpty], () => {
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
        </div>
        <div v-if="permitted && !forbidden && matrix" class="wb-stats">
          <div class="wb-stat">
            <span>员工</span>
            <strong>{{ matrix.summary.employee_count }}<em>人</em></strong>
          </div>
          <div class="wb-stat">
            <span>出勤</span>
            <strong>{{ matrix.summary.total_attendance_days }}<em>人天</em></strong>
          </div>
          <div class="wb-stat">
            <span>工时</span>
            <strong>{{ matrix.summary.total_hours }}<em>小时</em></strong>
          </div>
          <div class="wb-stat">
            <span>异常</span>
            <strong :class="{ 'is-danger': matrix.summary.abnormal_employees > 0 }">
              {{ matrix.summary.abnormal_employees }}<em>人</em>
            </strong>
          </div>
          <div v-if="canSeePay && matrix.summary.total_salary != null" class="wb-stat">
            <span>估算工资</span>
            <strong class="is-money">¥{{ formatMoney(matrix.summary.total_salary) }}</strong>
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
        <ElSelect v-model="department" filterable clearable aria-label="部门" placeholder="全部部门" class="wb-dept">
          <ElOption label="全部部门" value="" />
          <ElOption v-for="d in departmentList" :key="d.value" :label="d.label" :value="d.value" />
        </ElSelect>
        <ElInput
          v-model="keyword"
          clearable
          placeholder="搜索姓名或部门"
          class="wb-search"
          @keyup.enter="applySearch"
          @clear="applySearch"
        />
        <ElButton @click="applySearch">查询</ElButton>
        <ElButton @click="resetFilters">重置</ElButton>
        <ElCheckbox v-model="onlyAbnormal">仅看异常</ElCheckbox>
        <ElCheckbox v-model="includeEmpty">含无打卡</ElCheckbox>

        <div class="wb-actions">
          <ElButton v-if="canSchedule" @click="scheduleDialog = true">上班时间</ElButton>
          <ElButton v-if="canSeePay && canWrite" :disabled="loading || !matrix?.config" @click="openConfigDialog">计薪与推送</ElButton>
          <ElButton :loading="exporting" :disabled="loading || !matrix?.employees.length" @click="exportExcel">导出 Excel</ElButton>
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

    <section v-else class="wb-body erp-list-data">
      <div v-if="loading" class="wb-empty">正在加载 {{ month }} 考勤月表…</div>
      <div v-else-if="errorMessage" role="alert" class="wb-empty wb-error">
        {{ errorMessage }} <ElButton link type="primary" @click="loadMatrix">重新加载</ElButton>
      </div>

      <!-- 默认月表矩阵视图 -->
      <div v-else-if="viewMode === 'monthly'" class="att-matrix-wrap">
        <table v-if="matrix?.employees.length" class="att-matrix" :class="{ 'with-pay': canSeePay }"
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
              <th v-if="canSeePay" class="col-salary sticky-right" title="悬停金额查看明细或调整工资">估算工资（元）</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="emp in matrix.employees" :key="emp.user_id">
              <td class="col-name sticky-left" :title="`${emp.name}${emp.department_name ? ' · ' + emp.department_name : ''}`">
                <div class="emp-name">{{ emp.name }}</div>
                <div v-if="emp.department_name" class="emp-dept">{{ emp.department_name }}</div>
              </td>
              <td
                v-for="d in dayColumns"
                :key="d.ymd"
                class="col-day is-clickable"
                :class="{
                  'is-rest': d.isRest,
                  'has-override': emp.cells[d.ymd]?.has_override,
                  'is-abnormal-cell': emp.cells[d.ymd]?.is_abnormal,
                }"
                :title="cellTooltip(emp, d.ymd, emp.cells[d.ymd])"
                @click="openCellDialog(emp, d.ymd)"
              >
                <template v-if="emp.cells[d.ymd]">
                  <div v-if="emp.cells[d.ymd].label" class="cell-badge" :class="{ 'is-warn': emp.cells[d.ymd].is_abnormal }">
                    {{ emp.cells[d.ymd].label }}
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
                <span v-else class="punch-none">—</span>
              </td>
              <td class="col-total sticky-right-2">
                <div class="total-days">{{ emp.attendance_days }} 天</div>
                <div v-if="emp.total_hours > 0" class="total-hours">{{ emp.total_hours }}h</div>
                <div v-if="emp.missing_count || emp.late_count || emp.early_count" class="total-warns">
                  <span v-if="emp.missing_count" class="tag-deduct">缺{{ emp.missing_count }}</span>
                  <span v-if="emp.late_count" class="tag-deduct">迟{{ emp.late_count }}</span>
                  <span v-if="emp.early_count" class="tag-deduct">早{{ emp.early_count }}</span>
                </div>
              </td>
              <td v-if="canSeePay && emp.salary" class="col-salary sticky-right">
                <ElPopover trigger="hover" placement="left" :width="320" :show-after="120">
                  <template #reference>
                    <div class="salary-trigger">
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
                        <span v-if="emp.salary.bonus !== 0" class="tag-bonus">
                          {{ emp.salary.bonus > 0 ? '+' : '' }}奖{{ emp.salary.bonus }}
                        </span>
                      </div>
                    </div>
                  </template>
                  <div class="salary-pop">
                    <div class="pop-title">{{ emp.name }} · {{ matrix.month }} 工资明细</div>
                    <div class="pop-row">
                      <span>基础工资（应出勤 {{ emp.salary.required_days }} 天）</span>
                      <b>¥{{ formatMoney(emp.salary.base_salary) }}</b>
                    </div>
                    <div class="pop-row">
                      <span>全勤奖（无缺勤且无缺卡）</span>
                      <b :class="emp.salary.full_attendance_bonus > 0 ? 'txt-green' : 'txt-muted'">
                        +¥{{ formatMoney(emp.salary.full_attendance_bonus) }}
                      </b>
                    </div>
                    <div class="pop-row">
                      <span>
                        缺勤/缺卡扣款
                        <template v-if="emp.salary.deduct_days > 0">
                          （<template v-if="emp.salary.absent_days">缺勤{{ emp.salary.absent_days }}天</template>
                          <template v-if="emp.salary.absent_days && emp.salary.half_deduct_days">、</template>
                          <template v-if="emp.salary.half_deduct_days">缺卡{{ emp.salary.half_deduct_days }}次扣{{ emp.salary.half_deduct_days * 0.5 }}天</template>）
                        </template>
                      </span>
                      <b :class="emp.salary.deduct_amount > 0 ? 'txt-red' : 'txt-muted'">
                        -¥{{ formatMoney(emp.salary.deduct_amount) }}
                      </b>
                    </div>
                    <div class="pop-row">
                      <span>奖金</span>
                      <b :class="emp.salary.bonus !== 0 ? 'txt-blue' : 'txt-muted'">
                        {{ emp.salary.bonus >= 0 ? '+' : '' }}¥{{ formatMoney(emp.salary.bonus) }}
                      </b>
                    </div>
                    <div class="pop-divider" />
                    <div class="pop-row pop-final">
                      <span>合计估算工资</span>
                      <b>¥{{ formatMoney(emp.salary.final_salary) }}</b>
                    </div>
                    <div class="pop-note">迟到/早退默认不扣；点左侧日期格子可补录或设为免扣。</div>
                    <div v-if="canWrite" class="pop-edit-grid">
                      <label>
                        <span>底薪：</span>
                        <ElInputNumber
                          v-model="baseSalaryDrafts[emp.user_id]"
                          size="small"
                          :step="100"
                          :min="0"
                          :precision="2"
                          controls-position="right"
                        />
                      </label>
                      <label>
                        <span>奖金：</span>
                        <ElInputNumber
                          v-model="bonusDrafts[emp.user_id]"
                          size="small"
                          :step="50"
                          :precision="2"
                          controls-position="right"
                        />
                      </label>
                      <ElButton
                        type="primary"
                        size="small"
                        :loading="savingSalaryUser === emp.user_id"
                        @click="saveSalary(emp)"
                      >
                        保存工资设置
                      </ElButton>
                    </div>
                  </div>
                </ElPopover>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else-if="hasFilters" class="wb-empty">
          没有符合条件的考勤记录。<ElButton link type="primary" @click="resetFilters">清空筛选</ElButton>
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
              <th>部门</th>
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
              <td>{{ item.emp.department_name || '—' }}</td>
              <td>{{ item.date }}</td>
              <td :class="{ 'txt-red': item.cell.in_warn }">{{ item.cell.in_time || '—' }}</td>
              <td :class="{ 'txt-red': item.cell.out_warn }">{{ item.cell.out_time || '—' }}</td>
              <td>{{ item.cell.hours > 0 ? `${item.cell.hours}h` : '—' }}</td>
              <td>
                <span v-if="item.cell.label" class="cell-badge" :class="{ 'is-warn': item.cell.is_abnormal }">
                  {{ item.cell.label }}
                </span>
                <span v-if="item.cell.override?.remark" class="detail-remark">{{ item.cell.override.remark }}</span>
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
        <div v-else class="wb-empty">当前筛选条件下暂无明细记录。</div>
      </div>
    </section>

    <!-- 点击日期格子：核对与人工补录弹窗 -->
    <AppWindowDialog
      v-model="cellDialog"
      :title="`${activeCellEmp?.name || ''} · ${cellForm.work_date} ${canWrite ? '考勤核对与补录' : '考勤记录'}`"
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
          <ElFormItem label="备注说明">
            <ElInput v-model="cellForm.remark" type="textarea" :rows="2" maxlength="500" placeholder="例如：已报备外勤、忘打卡已核实" />
          </ElFormItem>
        </ElForm>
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

    <!-- 计薪与每晚推送配置弹窗 -->
    <AppWindowDialog v-if="canSeePay && canWrite" v-model="configDialog" title="考勤月表计薪与每晚推送设置" :width="500" height="auto">
      <ElForm label-width="120px" size="small">
        <ElFormItem label="默认基础工资">
          <ElInputNumber v-model="configForm.default_base_salary" :min="0" :step="100" :precision="2" />
          <span class="unit-hint">元/月（未单独调薪的员工默认用此值）</span>
        </ElFormItem>
        <ElFormItem label="默认全勤奖">
          <ElInputNumber v-model="configForm.default_full_attendance_bonus" :min="0" :step="50" :precision="2" />
          <span class="unit-hint">元/月</span>
        </ElFormItem>
        <ElFormItem label="同步时自动建员工">
          <ElSwitch v-model="configForm.auto_sync_employees" />
          <span class="unit-hint">发现企微新成员自动建 ERP 员工档案（不开登录账号）</span>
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

    <AttendanceScheduleDialog v-model="scheduleDialog" :month="month" @saved="loadMatrix" @forbidden="forbidden = true" />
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
.wb-toolbar .wb-dept { width: 160px; }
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
}

.emp-dept {
  font-size: 11px;
  color: var(--erp-color-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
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
  background: var(--erp-color-surface);
}

.att-matrix thead th.is-rest {
  background: var(--erp-color-subtle);
  color: var(--erp-color-text-secondary);
}

.att-matrix td.is-clickable {
  cursor: pointer;
  position: relative;
}

.att-matrix td.is-clickable:hover {
  background: var(--erp-table-selected);
}

.att-matrix td.has-override::after {
  content: '';
  position: absolute;
  top: 3px;
  right: 3px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--erp-color-brand);
}

.att-matrix td.is-abnormal-cell {
  background: color-mix(in srgb, var(--erp-color-danger-soft) 65%, var(--erp-table-background));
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

@media (max-width: 1440px) {
  .wb-title-left { gap: 10px; }
  .wb-stat { padding: 0 8px; }
  .wb-stat strong { font-size: 15px; }
  .wb-toolbar.erp-list-filters, .wb-actions { gap: 6px; }
  .wb-toolbar :deep(.el-date-editor.wb-month) { width: 136px; }
  .wb-toolbar .wb-search { width: 146px; }
  .wb-toolbar .wb-dept { width: 126px; }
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
