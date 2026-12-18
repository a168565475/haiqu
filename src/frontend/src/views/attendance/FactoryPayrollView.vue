<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  ElButton,
  ElDatePicker,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElMessageBox,
  ElPopover,
  ElTag,
} from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import EmployeeDirectoryLayout from '@/views/employees/EmployeeDirectoryLayout.vue'
import { useEmployeeDepartments } from '@/views/employees/useEmployeeDepartments'
import * as api from '@/api/attendance'
import type { PayType, PayrollItemRow, PayrollMonthResponse } from '@/types/attendance'
import { currentMonth, shanghaiDateTime, validMonth } from './attendancePresentation'

const route = useRoute()
const auth = useAuthStore()
const canView = computed(() => auth.hasPermission('attendance.view_payroll'))
const canManage = computed(() => auth.hasPermission('attendance.manage_payroll'))

function previousMonth(): string {
  const [y, m] = currentMonth().split('-').map(Number)
  if (!y || !m) return currentMonth()
  return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`
}

const initialMonth = typeof route.query.month === 'string' && validMonth(route.query.month)
  ? route.query.month
  : previousMonth()

const month = ref(initialMonth)
const isPastMonth = computed(() => month.value < currentMonth())
const department = ref('all')
const keyword = ref('')
const appliedSearch = ref('')

const data = ref<PayrollMonthResponse | null>(null)
const loading = ref(false)
const generating = ref(false)
const exporting = ref(false)
const savingItemId = ref<string | null>(null)
const statusBusy = ref(false)

const payDate = ref('')
const payDateChanged = computed(() => Boolean(data.value?.exists && payDate.value !== data.value.batch.pay_date))
const isLocked = computed(() => data.value?.batch.status !== 'DRAFT')

const allItems = computed(() => data.value?.items ?? [])
const matchingItems = computed(() => {
  const kw = appliedSearch.value.trim().toLowerCase()
  if (!kw) return allItems.value
  return allItems.value.filter(i =>
    `${i.employee_name} ${i.department_name} ${i.workshop_name || ''}`.toLowerCase().includes(kw),
  )
})
const { options: departmentOptions, activeLabel, visibleRows: visibleItems } = useEmployeeDepartments(
  () => data.value?.department_tree ?? [],
  () => matchingItems.value,
  department,
  () => allItems.value,
)
watch(departmentOptions, options => {
  if (!options.some(option => option.id === department.value)) department.value = 'all'
})

const displaySummary = computed(() => {
  const items = visibleItems.value
  const grossTotal = Math.round(items.reduce((s, i) => s + (i.gross_salary ?? calcLocalGross(i)), 0) * 100) / 100
  const companySsTotal = Math.round(items.reduce((s, i) => s + (i.social_security_company || 0), 0) * 100) / 100
  return {
    employee_count: items.length,
    gross_salary_total: grossTotal,
    social_security_total: Math.round(items.reduce((s, i) => s + (i.social_security_amount || 0), 0) * 100) / 100,
    income_tax_total: Math.round(items.reduce((s, i) => s + (i.income_tax_amount || 0), 0) * 100) / 100,
    company_total_cost: Math.round((grossTotal + companySsTotal) * 100) / 100,
    net_salary_total: Math.round(items.reduce((s, i) => s + calcLocalNet(i), 0) * 100) / 100,
  }
})

const STATUS_MAP: Record<string, { label: string; type: 'info' | 'warning' | 'success' }> = {
  DRAFT: { label: '草稿核算', type: 'warning' },
  CONFIRMED: { label: '已核对锁定', type: 'info' },
  PAID: { label: '已发放', type: 'success' },
}

const PAY_TYPE_LABELS: Record<PayType, string> = {
  HOURLY: '计时',
  PIECE: '计件',
  MIXED: '计时+计件',
}

function formatMoney(v?: number | null) {
  return Number(v ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function calcLocalGross(item: PayrollItemRow) {
  const gross =
    Number(item.base_salary || 0) +
    Number(item.piece_work_amount || 0) +
    Number(item.bonus_amount || 0) +
    Number(item.overtime_amount || 0) +
    Number(item.full_attendance_bonus || 0) -
    Number(item.attendance_deduction || 0) -
    Number(item.fine_amount || 0)
  return Math.max(0, Math.round(gross * 100) / 100)
}

function calcLocalNet(item: PayrollItemRow) {
  const net =
    calcLocalGross(item) -
    Number(item.social_security_amount || 0) -
    Number(item.income_tax_amount || 0) -
    Number(item.post_tax_deduction || 0)
  return Math.max(0, Math.round(net * 100) / 100)
}

async function loadPayroll() {
  if (!canView.value || !validMonth(month.value)) return
  const requestedMonth = month.value
  loading.value = true
  try {
    const result = await api.getPayrollMonth({ month: requestedMonth })
    if (requestedMonth !== month.value) return
    data.value = result
    payDate.value = result.batch.pay_date
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    if (requestedMonth === month.value) loading.value = false
  }
}

function applySearch() {
  appliedSearch.value = keyword.value.trim()
}

async function generateOrRefresh() {
  if (!canManage.value || generating.value || loading.value || isLocked.value || !payDate.value) return
  generating.value = true
  try {
    const res = await api.generatePayrollMonth({ month: month.value, pay_date: payDate.value })
    ElMessage.success(`已生成/刷新 ${res.month} 工资表（新增 ${res.created} 人，更新 ${res.updated} 人，已手填的计件/奖金/罚款已保留）`)
    await loadPayroll()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    generating.value = false
  }
}

async function saveRow(item: PayrollItemRow, extra: { reset_income_tax?: boolean; income_tax_amount?: number } = {}) {
  if (!canManage.value || isLocked.value || savingItemId.value === item.id) return
  savingItemId.value = item.id
  try {
    const updated = await api.updatePayrollItem(item.id, {
      pay_type: item.pay_type,
      base_salary: Number(item.base_salary || 0),
      piece_work_amount: Number(item.piece_work_amount || 0),
      bonus_amount: Number(item.bonus_amount || 0),
      overtime_amount: Number(item.overtime_amount || 0),
      full_attendance_bonus: Number(item.full_attendance_bonus || 0),
      attendance_deduction: Number(item.attendance_deduction || 0),
      fine_amount: Number(item.fine_amount || 0),
      social_security_amount: Number(item.social_security_amount || 0),
      post_tax_deduction: Number(item.post_tax_deduction || 0),
      remark: item.remark,
      ...extra,
    })
    Object.assign(item, updated)
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    savingItemId.value = null
  }
}

async function changeStatus(target: 'DRAFT' | 'CONFIRMED' | 'PAID') {
  if (!canManage.value || statusBusy.value) return
  const labels = { DRAFT: '解锁退回草稿', CONFIRMED: '核对确认并锁定', PAID: '标记为已发放' }
  try {
    await ElMessageBox.confirm(`确认将 ${month.value} 工资表「${labels[target]}」吗？`, '操作确认', {
      type: 'warning',
    })
  } catch {
    return
  }
  statusBusy.value = true
  try {
    await api.updatePayrollBatchStatus({ month: month.value, status: target })
    ElMessage.success(`已${labels[target]}`)
    await loadPayroll()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    statusBusy.value = false
  }
}

async function exportExcel() {
  if (exporting.value || payDateChanged.value || !visibleItems.value.length) return
  exporting.value = true
  try {
    const blob = await api.exportPayrollExcelBlob({
      directory: department.value,
      month: month.value,
      ...(appliedSearch.value ? { search: appliedSearch.value } : {}),
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `工厂月度工资表-${month.value}.xlsx`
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

watch(month, () => {
  data.value = null
  payDate.value = ''
  void loadPayroll()
}, { immediate: true })
</script>

<template>
  <div class="pr-page erp-glass-list">
    <section v-glass-spotlight class="pr-header erp-list-filter">
      <header class="pr-title-row">
        <div class="pr-title-left">
          <h1>工资管理</h1>
          <ElTag v-if="data" :type="STATUS_MAP[data.batch.status]?.type || 'info'" size="small">
            {{ STATUS_MAP[data.batch.status]?.label || data.batch.status }}
          </ElTag>
          <ElTag
            v-if="isPastMonth && data?.attendance_submission?.submitted"
            type="success"
            size="small"
          >
            考勤已提交（{{ data.attendance_submission.submitted_by_name }} · {{ shanghaiDateTime(data.attendance_submission.submitted_at) }}）
          </ElTag>
          <ElTag
            v-else-if="isPastMonth && data"
            type="warning"
            size="small"
          >
            考勤：行政核对中
          </ElTag>
          <span v-if="data" class="pay-date-badge">
            发薪日
            <ElDatePicker
              v-if="canManage && !isLocked"
              v-model="payDate"
              aria-label="实际发薪日"
              type="date"
              value-format="YYYY-MM-DD"
              size="small"
              style="width: 136px"
              :clearable="false"
              :editable="false"
              :disabled="generating || loading || statusBusy"
            />
            <template v-else>{{ data.batch.pay_date }}</template>
            <span v-if="payDateChanged">请刷新考勤并重算</span>
          </span>
        </div>

        <div v-if="canView && data" class="pr-stats">
          <div class="pr-stat">
            <span>发薪</span>
            <strong>{{ displaySummary.employee_count }}<em>人</em></strong>
          </div>
          <div class="pr-stat">
            <span>应发(税前)</span>
            <strong>¥{{ formatMoney(displaySummary.gross_salary_total) }}</strong>
          </div>
          <div class="pr-stat">
            <span>社保+个税</span>
            <strong class="txt-red">-¥{{ formatMoney(displaySummary.social_security_total + displaySummary.income_tax_total) }}</strong>
          </div>
          <div class="pr-stat">
            <span>实发合计</span>
            <strong class="txt-warm">¥{{ formatMoney(displaySummary.net_salary_total) }}</strong>
          </div>
          <div class="pr-stat" title="应发工资合计 + 公司承担社保合计">
            <span>公司总成本</span>
            <strong>¥{{ formatMoney(displaySummary.company_total_cost) }}</strong>
          </div>
        </div>
      </header>

      <div v-if="canView" class="pr-toolbar erp-list-filters">
        <ElDatePicker
          v-model="month"
          type="month"
          format="YYYY 年 MM 月"
          value-format="YYYY-MM"
          :clearable="false"
          :editable="false"
          class="pr-month"
        />
        <ElInput
          v-model="keyword"
          clearable
          placeholder="搜索姓名、部门或车间"
          class="pr-search"
          @keyup.enter="applySearch"
          @clear="applySearch"
        />
        <ElButton @click="applySearch">查询</ElButton>

        <div class="pr-actions">
          <ElButton
            v-if="canManage && !isLocked"
            type="primary"
            :loading="generating"
            @click="generateOrRefresh"
          >
            {{ data?.exists ? '刷新考勤并重算' : '从考勤生成工资表' }}
          </ElButton>
          <ElButton
            v-if="canManage && data?.exists && data.batch.status === 'DRAFT'"
            type="warning"
            plain
            :loading="statusBusy"
            :disabled="payDateChanged || generating"
            @click="changeStatus('CONFIRMED')"
          >
            核对锁定
          </ElButton>
          <ElButton
            v-if="canManage && data?.exists && data.batch.status === 'CONFIRMED'"
            type="success"
            :loading="statusBusy"
            @click="changeStatus('PAID')"
          >
            标记已发放
          </ElButton>
          <ElButton
            v-if="canManage && data?.exists && data.batch.status !== 'DRAFT'"
            plain
            :loading="statusBusy"
            @click="changeStatus('DRAFT')"
          >
            退回草稿
          </ElButton>
          <ElButton :loading="exporting" :disabled="!visibleItems.length || payDateChanged" @click="exportExcel">
            导出工资 Excel
          </ElButton>
        </div>
      </div>
    </section>

    <p v-if="!canView" class="pr-empty erp-list-surface">
      当前账号无权查看工厂工资，请联系管理员在角色权限中开通「查看工厂工资」。
    </p>

    <EmployeeDirectoryLayout v-else v-model="department" :options="departmentOptions">
      <section class="pr-body erp-list-data">
        <div v-if="loading" class="pr-empty">正在加载 {{ month }} 工厂工资表…</div>
        <div v-else-if="!data?.exists || !data.items.length" class="pr-empty">
          <p>{{ month }} 尚未生成工厂工资表。</p>
          <p class="pr-sub-tip">请先在左侧菜单「薪资档案」设置好工厂员工底薪、社保与个税，再点击上方「从考勤生成工资表」。</p>
        </div>
        <div v-else-if="!visibleItems.length" class="pr-empty">
          {{ activeLabel || '当前筛选下' }}暂无工资记录。
        </div>
        <div v-else class="erp-list-table-frame pr-table-frame">
          <div class="erp-list-table-scroll">
            <table class="pr-table erp-list-native-table erp-list-native-table--nowrap erp-table-editor" aria-label="工厂月度工资表">
              <thead>
                <tr>
                  <th class="sticky-left" style="min-width: 146px">姓名</th>
                  <th style="min-width: 112px">考勤汇总</th>
                  <th class="center" style="width: 132px; min-width: 132px">基础工资</th>
                  <th class="center" style="width: 132px; min-width: 132px">计件工资</th>
                  <th class="center" style="width: 132px; min-width: 132px">奖金</th>
                  <th class="center" style="width: 132px; min-width: 132px">加班费</th>
                  <th class="center" style="width: 132px; min-width: 132px">全勤奖</th>
                  <th class="center" style="width: 132px; min-width: 132px">考勤扣款</th>
                  <th class="center" style="width: 132px; min-width: 132px">罚款</th>
                  <th class="num" style="min-width: 102px">应发(税前)</th>
                  <th class="center" style="width: 132px; min-width: 132px">社保(个人)</th>
                  <th class="center" style="width: 138px; min-width: 138px">个人所得税</th>
                  <th class="center" style="width: 132px; min-width: 132px">预支</th>
                  <th style="min-width: 150px">备注/说明</th>
                  <th class="sticky-right num" style="min-width: 116px">实发工资</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in visibleItems" :key="item.id">
                  <td class="sticky-left">
                    <div class="emp-name-row">
                      <span class="emp-name">{{ item.employee_name }}</span>
                      <ElTag size="small" :type="item.pay_type === 'PIECE' ? 'warning' : item.pay_type === 'MIXED' ? 'success' : 'info'">
                        {{ PAY_TYPE_LABELS[item.pay_type] }}
                      </ElTag>
                    </div>
                    <div class="emp-dept" :title="item.department_name">{{ item.department_name || '—' }}</div>
                  </td>
                  <td>
                    <div class="att-days">{{ item.attendance_days }} 天 / {{ item.total_hours }}h</div>
                    <div class="att-tags">
                      <span v-if="item.absent_days > 0" class="tag-red">旷{{ item.absent_days }}</span>
                      <span v-if="item.leave_days > 0" class="tag-amber">假{{ item.leave_days }}</span>
                      <span v-if="item.missing_count > 0" class="tag-red">缺{{ item.missing_count }}</span>
                      <span v-if="item.late_count > 0" class="tag-amber">迟{{ item.late_count }}</span>
                      <span v-if="item.early_count > 0" class="tag-amber">早{{ item.early_count }}</span>
                    </div>
                  </td>
                  <td class="pr-editor">
                    <ElInputNumber
                      v-model="item.base_salary"
                      :min="0"
                      :step="100"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="pr-editor">
                    <ElInputNumber
                      v-model="item.piece_work_amount"
                      :min="0"
                      :step="100"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      :class="{ 'highlight-piece': item.pay_type !== 'HOURLY' }"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="pr-editor">
                    <ElInputNumber
                      v-model="item.bonus_amount"
                      :step="50"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="pr-editor">
                    <ElInputNumber
                      v-model="item.overtime_amount"
                      :min="0"
                      :step="50"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="pr-editor">
                    <ElInputNumber
                      v-model="item.full_attendance_bonus"
                      :min="0"
                      :step="50"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="pr-editor">
                    <ElPopover trigger="hover" placement="top" :width="260">
                      <template #reference>
                        <ElInputNumber
                          v-model="item.attendance_deduction"
                          :min="0"
                          :step="10"
                          :precision="2"
                          :disabled="!canManage || isLocked"
                          @change="saveRow(item)"
                        />
                      </template>
                      <div class="ded-pop">
                        <div class="ded-title">考勤扣款明细（按人事规则自动算）</div>
                        <div>计薪基准：{{ item.attendance_deduction_detail?.basis_days ?? item.required_days }} 天（日薪 ¥{{ formatMoney(item.attendance_deduction_detail?.daily_rate) }}）</div>
                        <div>迟到扣款：¥{{ formatMoney(item.attendance_deduction_detail?.late_deduction) }}（超免计 {{ item.attendance_deduction_detail?.late_minutes ?? 0 }} 分钟）</div>
                        <div>早退扣款：¥{{ formatMoney(item.attendance_deduction_detail?.early_deduction) }}（{{ item.attendance_deduction_detail?.early_minutes ?? 0 }} 分钟）</div>
                        <div>缺卡扣款：¥{{ formatMoney(item.attendance_deduction_detail?.missing_deduction) }}（已补卡 {{ item.attendance_deduction_detail?.patch_count ?? 0 }}/{{ item.attendance_deduction_detail?.free_patches_limit ?? 3 }} 次）</div>
                        <div>旷工扣款：¥{{ formatMoney(item.attendance_deduction_detail?.absent_deduction) }}（旷工 {{ item.absent_days }} 天）</div>
                        <div>请假扣款：¥{{ formatMoney(item.attendance_deduction_detail?.leave_deduction) }}（超月休 {{ item.attendance_deduction_detail?.billable_leave_days ?? 0 }} 天）</div>
                      </div>
                    </ElPopover>
                  </td>
                  <td class="pr-editor">
                    <ElPopover
                      v-if="item.attendance_deduction_detail?.daily_fines?.length"
                      trigger="hover"
                      placement="top"
                      :width="280"
                    >
                      <template #reference>
                        <ElInputNumber
                          v-model="item.fine_amount"
                          :min="0"
                          :step="10"
                          :precision="2"
                          :disabled="!canManage || isLocked"
                          @change="saveRow(item)"
                        />
                      </template>
                      <div class="ded-pop">
                        <div class="ded-title">考勤日扣款/罚款明细（自动汇总）</div>
                        <div v-for="df in item.attendance_deduction_detail.daily_fines" :key="df.date">
                          {{ df.date }}：<strong>-¥{{ formatMoney(df.amount) }}</strong>
                          <span v-if="df.reason">（{{ df.reason }}）</span>
                          <span v-if="df.attachment_count > 0"> [图{{ df.attachment_count }}]</span>
                        </div>
                      </div>
                    </ElPopover>
                    <ElInputNumber
                      v-else
                      v-model="item.fine_amount"
                      :min="0"
                      :step="10"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="gross-cell">
                    <strong>¥{{ formatMoney(calcLocalGross(item)) }}</strong>
                  </td>
                  <td class="pr-editor">
                    <ElInputNumber
                      v-model="item.social_security_amount"
                      :min="0"
                      :step="50"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="pr-editor">
                    <ElPopover trigger="hover" placement="top" :width="290">
                      <template #reference>
                        <div class="tax-cell">
                          <ElInputNumber
                            v-model="item.income_tax_amount"
                            :min="0"
                            :step="10"
                            :precision="2"
                            :disabled="!canManage || isLocked"
                            @change="saveRow(item, { income_tax_amount: Number(item.income_tax_amount ?? 0) })"
                          />
                          <button
                            v-if="item.manual_income_tax && canManage && !isLocked"
                            type="button"
                            class="tax-reset-btn"
                            title="当前为手工税额，点击恢复累计预扣法自动计算"
                            @click="saveRow(item, { reset_income_tax: true })"
                          >
                            重算
                          </button>
                        </div>
                      </template>
                      <div class="ded-pop">
                        <div class="ded-title">
                          个人所得税明细（{{ item.manual_income_tax ? '已手填覆盖' : item.attendance_deduction_detail?.tax_detail?.tax_enabled === false ? '自动计税已关闭' : '累计预扣法自动算' }}）
                        </div>
                        <template v-if="item.attendance_deduction_detail?.tax_detail">
                          <div>累计月份：{{ item.attendance_deduction_detail.tax_detail.months }} 个月</div>
                          <div>累计应发收入：¥{{ formatMoney(item.attendance_deduction_detail.tax_detail.cum_gross) }}</div>
                          <div>减：基本减除 ¥{{ formatMoney(item.attendance_deduction_detail.tax_detail.cum_standard_deduction) }}</div>
                          <div>减：累计个人社保 ¥{{ formatMoney(item.attendance_deduction_detail.tax_detail.cum_social_security) }}</div>
                          <div>减：累计专项附加 ¥{{ formatMoney(item.attendance_deduction_detail.tax_detail.cum_special_deduction) }}</div>
                          <div>累计应纳税所得额：¥{{ formatMoney(item.attendance_deduction_detail.tax_detail.cum_taxable_income) }}</div>
                          <div>
                            适用税率：{{ Math.round(item.attendance_deduction_detail.tax_detail.tax_rate * 100) }}%
                            （速算扣除 ¥{{ formatMoney(item.attendance_deduction_detail.tax_detail.quick_deduction) }}）
                          </div>
                          <div>本月应扣个税：<strong>¥{{ formatMoney(item.income_tax_amount) }}</strong></div>
                        </template>
                        <div v-else>保存或刷新后按 2026 累计预扣法自动计算，也可按扣缴端直接手改。</div>
                      </div>
                    </ElPopover>
                  </td>
                  <td class="pr-editor">
                    <ElPopover
                      v-if="item.attendance_deduction_detail?.daily_advances?.length"
                      trigger="hover"
                      placement="top"
                      :width="280"
                    >
                      <template #reference>
                        <ElInputNumber
                          v-model="item.post_tax_deduction"
                          :min="0"
                          :step="50"
                          :precision="2"
                          :disabled="!canManage || isLocked"
                          @change="saveRow(item)"
                        />
                      </template>
                      <div class="ded-pop">
                        <div class="ded-title">本月预支明细（按应发工资正常计税，实发时扣除预支）</div>
                        <div v-for="da in item.attendance_deduction_detail.daily_advances" :key="da.date">
                          {{ da.date }}：<strong>-¥{{ formatMoney(da.amount) }}</strong>
                          <span v-if="da.reason">（{{ da.reason }}）</span>
                          <span v-if="da.attachment_count > 0"> [图{{ da.attachment_count }}]</span>
                        </div>
                      </div>
                    </ElPopover>
                    <ElInputNumber
                      v-else
                      v-model="item.post_tax_deduction"
                      :min="0"
                      :step="50"
                      :precision="2"
                      :disabled="!canManage || isLocked"
                      @change="saveRow(item)"
                    />
                  </td>
                  <td class="pr-editor">
                    <ElInput
                      v-model="item.remark"
                      maxlength="500"
                      placeholder="备注"
                      :disabled="!canManage || isLocked"
                      @blur="saveRow(item)"
                    />
                  </td>
                  <td class="sticky-right net-cell">
                    <strong>¥{{ formatMoney(calcLocalNet(item)) }}</strong>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </EmployeeDirectoryLayout>
  </div>
</template>

<style scoped lang="scss">
.pr-page.erp-glass-list {
  flex: 1;
  width: 100%;
  overflow: hidden;
  font-size: 13px;
}

.pr-header.erp-list-filter {
  flex: none;
  padding: 10px 16px 12px;
}

.pr-title-row,
.pr-title-left,
.pr-stats,
.pr-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}

.pr-title-row {
  justify-content: space-between;
}

.pr-title-left h1 {
  margin: 0;
  font-size: 32px;
  line-height: 40px;
  font-weight: 700;
  white-space: nowrap;
}

.pay-date-badge {
  font-size: 12px;
  color: var(--erp-color-text-secondary);
  white-space: nowrap;
}

.pr-stats {
  gap: 6px 0;
  padding: 6px 0;
  border: 1px solid var(--erp-glass-border);
  border-radius: var(--erp-radius-control);
  background: var(--erp-glass-inner-background);
}

.pr-stat {
  display: flex;
  align-items: baseline;
  gap: 6px;
  padding: 0 12px;
  font-size: 12px;
  white-space: nowrap;
  color: var(--erp-color-text-secondary);
}

.pr-stat + .pr-stat {
  border-left: 1px solid var(--erp-color-border);
}

.pr-stat strong {
  font-size: 16px;
  line-height: 22px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--erp-color-text-primary);
}

.pr-stat strong em {
  margin-left: 2px;
  font: normal 12px var(--erp-font-body);
  color: var(--erp-color-text-secondary);
}

.pr-toolbar.erp-list-filters {
  margin-top: 10px;
  gap: 8px;
}

.pr-toolbar :deep(.el-date-editor.pr-month) { width: 146px; }
.pr-dept { width: 156px; }
.pr-search { width: 168px; }

.pr-actions {
  gap: 8px;
  margin-left: auto;
}

.pr-toolbar :deep(.el-button + .el-button) {
  margin-left: 0;
}

.pr-body.erp-list-data {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 12px 14px;
  overflow: hidden;
}

.pr-table-frame {
  flex: 1;
  min-height: 0;
}

.pr-table {
  width: max-content;
  min-width: 100%;
  font-size: 12px;
}

.pr-table :is(th, td) {
  padding: 6px 8px;
  vertical-align: middle;
}

.pr-table .pr-editor {
  padding-inline: 4px;
}

.pr-editor :deep(.el-input-number) {
  width: 125px;
  font-variant-numeric: tabular-nums;
}

.pr-editor :deep(.el-input-number .el-input__wrapper) {
  padding-inline: 24px !important;
}

.pr-editor :deep(.el-input-number .el-input__inner) {
  padding-inline: 0 !important;
}

.pr-editor :deep(.el-input-number__decrease),
.pr-editor :deep(.el-input-number__increase) {
  width: 24px;
  inset-block: 0;
  border-block: 1px solid transparent;
  background-clip: padding-box;
}

.pr-table .sticky-left {
  position: sticky;
  left: 0;
  z-index: 2;
  background: var(--erp-table-background);
  box-shadow: 2px 0 4px rgba(15, 23, 42, 0.05);
}

.pr-table .sticky-right {
  position: sticky;
  right: 0;
  z-index: 2;
  background: var(--erp-table-background);
  box-shadow: -2px 0 4px rgba(15, 23, 42, 0.05);
}

.pr-table thead th.sticky-left,
.pr-table thead th.sticky-right {
  z-index: 4;
  background: var(--erp-table-header-background, var(--erp-table-background));
}

.pr-table tbody tr:hover td.sticky-left,
.pr-table tbody tr:hover td.sticky-right {
  background: var(--erp-table-hover);
}

.emp-name-row {
  display: inline-flex;
  align-items: flex-start;
  gap: 3px;
}
.emp-name-row :deep(.el-tag) {
  flex: none;
  transform: translateY(-3px);
}

.emp-name {
  font-weight: 600;
  color: var(--erp-color-text-primary);
}

.emp-dept {
  font-size: 11px;
  color: var(--erp-color-text-secondary);
  max-width: 130px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.att-days {
  font-weight: 500;
  color: var(--erp-color-text-primary);
  font-variant-numeric: tabular-nums;
}

.att-tags {
  display: flex;
  gap: 3px;
  flex-wrap: wrap;
  margin-top: 2px;
}

.tag-red {
  font-size: 10px;
  padding: 0 4px;
  border-radius: 3px;
  background: rgba(220, 38, 38, 0.12);
  color: var(--erp-color-danger);
}

.tag-amber {
  font-size: 10px;
  padding: 0 4px;
  border-radius: 3px;
  background: rgba(217, 119, 6, 0.14);
  color: var(--erp-color-warning);
}

.num-input { width: 110px; font-variant-numeric: tabular-nums; }
.num-input-sm { width: 104px; font-variant-numeric: tabular-nums; }

.highlight-piece :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px rgba(217, 119, 6, 0.55) inset;
  background: rgba(254, 243, 199, 0.35);
}

.gross-cell {
  text-align: right;
  font-variant-numeric: tabular-nums;
  color: var(--erp-color-text-primary);
}

.net-cell {
  text-align: right;
  font-size: 13px;
  color: #c84e28;
  font-variant-numeric: tabular-nums;
  padding-right: 12px !important;
}

.tax-cell {
  display: flex;
  align-items: center;
  gap: 4px;
}

.tax-reset-btn {
  flex: none;
  padding: 2px 6px;
  border: 1px solid var(--erp-color-border);
  border-radius: 4px;
  background: var(--erp-glass-inner-background);
  color: var(--erp-color-brand);
  font-size: 11px;
  cursor: pointer;
}

.tax-reset-btn:hover {
  background: var(--erp-table-selected);
}

.ded-pop {
  font-size: 12px;
  line-height: 1.7;
  color: var(--erp-color-text-primary);
}

.ded-title {
  font-weight: 600;
  margin-bottom: 4px;
}

.pr-empty {
  padding: 56px 20px;
  text-align: center;
  color: var(--erp-color-text-secondary);
}

.pr-sub-tip {
  font-size: 12px;
  color: var(--erp-color-text-secondary);
}

.txt-green { color: var(--erp-color-success); }
.txt-red { color: var(--erp-color-danger); }
.txt-blue,
.txt-brand { color: var(--erp-color-brand); }
.txt-warm { color: #c84e28; }
</style>
