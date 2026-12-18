<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElButton,
  ElDatePicker,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPopover,
  ElSelect,
  ElTabPane,
  ElTabs,
  ElTag,
} from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import * as api from '@/api/attendance'
import type { PayType, PayrollItemRow, PayrollMonthResponse } from '@/types/attendance'
import FactoryPayrollProfilePanel from '@/views/employees/FactoryPayrollProfilePanel.vue'
import AttendanceDeductionRuleDialog from './AttendanceDeductionRuleDialog.vue'
import AttendanceRuleScheduleDialog from './AttendanceRuleScheduleDialog.vue'
import SocialSecurityDialog from './SocialSecurityDialog.vue'
import { currentMonth, validMonth } from './attendancePresentation'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const canView = computed(() => auth.hasPermission('attendance.view_payroll'))
const canManage = computed(() => auth.hasPermission('attendance.manage_payroll'))
const canSchedule = computed(() => auth.hasPermission('attendance.view_attendance') && auth.hasPermission('attendance.manage_schedule'))
const canViewAttendance = computed(() => auth.hasPermission('attendance.view_attendance'))
const activeSection = ref<'monthly' | 'profiles'>('monthly')

const initialMonth = typeof route.query.month === 'string' && validMonth(route.query.month)
  ? route.query.month
  : currentMonth()

const month = ref(initialMonth)
const department = ref('')
const keyword = ref('')
const appliedSearch = ref('')

const data = ref<PayrollMonthResponse | null>(null)
const loading = ref(false)
const generating = ref(false)
const exporting = ref(false)
const savingItemId = ref<string | null>(null)
const statusBusy = ref(false)
const ruleDialog = ref(false)
const scheduleDialog = ref(false)
const ssDialog = ref(false)

const payDate = ref('')
const payDateChanged = computed(() => Boolean(data.value?.exists && payDate.value !== data.value.batch.pay_date))
const isLocked = computed(() => data.value?.batch.status !== 'DRAFT')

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
  loading.value = true
  try {
    data.value = await api.getPayrollMonth({
      month: month.value,
      ...(department.value ? { department: department.value } : {}),
      ...(appliedSearch.value ? { search: appliedSearch.value } : {}),
    })
    payDate.value = data.value.batch.pay_date
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    loading.value = false
  }
}

function applySearch() {
  appliedSearch.value = keyword.value.trim()
  void loadPayroll()
}

async function generateOrRefresh() {
  if (!canManage.value || generating.value) return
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
    // 重新汇总顶部卡片
    if (data.value) {
      const items = data.value.items
      const grossTotal = Math.round(items.reduce((s, i) => s + (i.gross_salary ?? calcLocalGross(i)), 0) * 100) / 100
      const companySsTotal = Math.round(items.reduce((s, i) => s + (i.social_security_company || 0), 0) * 100) / 100
      data.value.summary = {
        employee_count: items.length,
        base_salary_total: Math.round(items.reduce((s, i) => s + i.base_salary, 0) * 100) / 100,
        piece_work_total: Math.round(items.reduce((s, i) => s + i.piece_work_amount, 0) * 100) / 100,
        extra_total: Math.round(items.reduce((s, i) => s + i.bonus_amount + i.overtime_amount + i.full_attendance_bonus, 0) * 100) / 100,
        deduction_total: Math.round(items.reduce((s, i) => s + i.attendance_deduction + i.fine_amount, 0) * 100) / 100,
        gross_salary_total: grossTotal,
        social_security_total: Math.round(items.reduce((s, i) => s + i.social_security_amount, 0) * 100) / 100,
        income_tax_total: Math.round(items.reduce((s, i) => s + (i.income_tax_amount || 0), 0) * 100) / 100,
        post_tax_deduction_total: Math.round(items.reduce((s, i) => s + (i.post_tax_deduction || 0), 0) * 100) / 100,
        company_social_security_total: companySsTotal,
        company_total_cost: Math.round((grossTotal + companySsTotal) * 100) / 100,
        net_salary_total: Math.round(items.reduce((s, i) => s + i.net_salary, 0) * 100) / 100,
      }
    }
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
  if (exporting.value) return
  exporting.value = true
  try {
    const blob = await api.exportPayrollExcelBlob({
      month: month.value,
      ...(department.value ? { department: department.value } : {}),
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

watch([month, department], () => {
  void loadPayroll()
}, { immediate: true })
watch(activeSection, (next) => {
  if (next === 'monthly') void loadPayroll()
})
</script>

<template>
  <FactoryPayrollProfilePanel v-if="canView && activeSection === 'profiles'">
    <template #employeeHeading>
      <div class="pr-section-heading">
        <h1>工资管理</h1>
        <ElTabs v-model="activeSection" class="pr-section-tabs" aria-label="工资模块切换">
          <ElTabPane name="monthly" label="月度工资表" />
          <ElTabPane name="profiles" label="工厂薪资档案（含社保）" />
        </ElTabs>
      </div>
    </template>
  </FactoryPayrollProfilePanel>
  <div v-else class="pr-page erp-glass-list">
    <section class="pr-header erp-list-filter">
      <header class="pr-title-row">
        <div class="pr-title-left">
          <h1>工资管理</h1>
          <ElTabs v-if="canView" v-model="activeSection" class="pr-section-tabs" aria-label="工资模块切换">
            <ElTabPane name="monthly" label="月度工资表" />
            <ElTabPane name="profiles" label="工厂薪资档案（含社保）" />
          </ElTabs>
          <ElTag v-if="data" :type="STATUS_MAP[data.batch.status]?.type || 'info'" size="small">
            {{ STATUS_MAP[data.batch.status]?.label || data.batch.status }}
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
            <span>发薪人数</span>
            <strong>{{ data.summary.employee_count }}<em>人</em></strong>
          </div>
          <div class="pr-stat">
            <span>基础工资</span>
            <strong>¥{{ formatMoney(data.summary.base_salary_total) }}</strong>
          </div>
          <div class="pr-stat">
            <span>计件工资</span>
            <strong>¥{{ formatMoney(data.summary.piece_work_total) }}</strong>
          </div>
          <div class="pr-stat">
            <span>应发工资(税前)</span>
            <strong class="txt-blue">¥{{ formatMoney(data.summary.gross_salary_total) }}</strong>
          </div>
          <div class="pr-stat">
            <span>个人社保+个税</span>
            <strong class="txt-red">-¥{{ formatMoney(data.summary.social_security_total + data.summary.income_tax_total) }}</strong>
          </div>
          <div class="pr-stat">
            <span>实发工资合计</span>
            <strong class="txt-green">¥{{ formatMoney(data.summary.net_salary_total) }}</strong>
          </div>
          <div class="pr-stat" title="应发工资合计 + 公司承担社保合计">
            <span>公司总成本</span>
            <strong>¥{{ formatMoney(data.summary.company_total_cost) }}</strong>
          </div>
        </div>
      </header>

      <div v-if="canView" class="pr-toolbar">
        <ElDatePicker
          v-model="month"
          type="month"
          format="YYYY 年 MM 月"
          value-format="YYYY-MM"
          :clearable="false"
          :editable="false"
          class="pr-month"
        />
        <ElSelect v-model="department" clearable filterable placeholder="全部工厂部门" class="pr-dept">
          <ElOption label="全部工厂部门" value="" />
          <ElOption v-for="d in data?.departments ?? []" :key="d" :label="d" :value="d" />
        </ElSelect>
        <ElInput
          v-model="keyword"
          clearable
          placeholder="搜索姓名或部门"
          class="pr-search"
          @keyup.enter="applySearch"
          @clear="applySearch"
        />
        <ElButton @click="applySearch">查询</ElButton>

        <div class="pr-actions">
          <ElButton v-if="canViewAttendance" @click="router.push({ name: 'attendance-workbench' })">考勤月表</ElButton>
          <ElButton v-if="canSchedule" @click="scheduleDialog = true">月度排班/节假日</ElButton>
          <ElButton v-if="canManage" @click="ssDialog = true">社保设置</ElButton>
          <ElButton v-if="canManage" @click="ruleDialog = true">扣款与部门规则</ElButton>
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
          <ElButton :loading="exporting" :disabled="!data?.items.length || payDateChanged" @click="exportExcel">
            导出工资 Excel
          </ElButton>
        </div>
      </div>
    </section>

    <p v-if="!canView" class="pr-empty erp-list-surface">
      当前账号无权查看工厂工资，请联系管理员在角色权限中开通「查看工厂工资」。
    </p>

    <section v-else class="pr-body erp-list-data">
      <div v-if="loading" class="pr-empty">正在加载 {{ month }} 工厂工资表…</div>
      <div v-else-if="!data?.exists || !data.items.length" class="pr-empty">
        <p>{{ month }} 尚未生成工厂工资表。</p>
        <p class="pr-sub-tip">请先切换到上方「工厂薪资档案（含社保）」设置好工厂员工底薪与社保，再点击上方「从考勤生成工资表」。</p>
      </div>
      <div v-else class="pr-scroll">
        <table class="pr-table">
          <thead>
            <tr>
              <th class="sticky-left" style="min-width: 112px">姓名 / 部门</th>
              <th style="min-width: 82px">计薪方式</th>
              <th style="min-width: 118px">考勤汇总</th>
              <th style="min-width: 112px">基础工资</th>
              <th style="min-width: 112px">计件工资(手填)</th>
              <th style="min-width: 102px">奖金</th>
              <th style="min-width: 102px">加班费</th>
              <th style="min-width: 102px">全勤奖</th>
              <th style="min-width: 112px">考勤扣款</th>
              <th style="min-width: 102px">罚款</th>
              <th style="min-width: 104px">应发(税前)</th>
              <th style="min-width: 106px">社保(个人)</th>
              <th style="min-width: 108px">个人所得税</th>
              <th style="min-width: 106px">借支/税后扣</th>
              <th style="min-width: 150px">备注/扣款说明</th>
              <th class="sticky-right" style="min-width: 116px">实发工资</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in data.items" :key="item.id">
              <td class="sticky-left">
                <div class="emp-name">{{ item.employee_name }}</div>
                <div class="emp-dept" :title="item.department_name">{{ item.department_name || '—' }}</div>
              </td>
              <td>
                <ElTag size="small" :type="item.pay_type === 'PIECE' ? 'warning' : item.pay_type === 'MIXED' ? 'success' : 'info'">
                  {{ PAY_TYPE_LABELS[item.pay_type] }}
                </ElTag>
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
              <td>
                <ElInputNumber
                  v-model="item.base_salary"
                  size="small"
                  :min="0"
                  :step="100"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input"
                  @change="saveRow(item)"
                />
              </td>
              <td>
                <ElInputNumber
                  v-model="item.piece_work_amount"
                  size="small"
                  :min="0"
                  :step="100"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input"
                  :class="{ 'highlight-piece': item.pay_type !== 'HOURLY' }"
                  @change="saveRow(item)"
                />
              </td>
              <td>
                <ElInputNumber
                  v-model="item.bonus_amount"
                  size="small"
                  :step="50"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input-sm"
                  @change="saveRow(item)"
                />
              </td>
              <td>
                <ElInputNumber
                  v-model="item.overtime_amount"
                  size="small"
                  :min="0"
                  :step="50"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input-sm"
                  @change="saveRow(item)"
                />
              </td>
              <td>
                <ElInputNumber
                  v-model="item.full_attendance_bonus"
                  size="small"
                  :min="0"
                  :step="50"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input-sm"
                  @change="saveRow(item)"
                />
              </td>
              <td>
                <ElPopover trigger="hover" placement="top" :width="260">
                  <template #reference>
                    <ElInputNumber
                      v-model="item.attendance_deduction"
                      size="small"
                      :min="0"
                      :step="10"
                      :precision="2"
                      controls-position="right"
                      :disabled="!canManage || isLocked"
                      class="num-input"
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
              <td>
                <ElPopover
                  v-if="item.attendance_deduction_detail?.daily_fines?.length"
                  trigger="hover"
                  placement="top"
                  :width="280"
                >
                  <template #reference>
                    <ElInputNumber
                      v-model="item.fine_amount"
                      size="small"
                      :min="0"
                      :step="10"
                      :precision="2"
                      controls-position="right"
                      :disabled="!canManage || isLocked"
                      class="num-input-sm"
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
                  size="small"
                  :min="0"
                  :step="10"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input-sm"
                  @change="saveRow(item)"
                />
              </td>
              <td class="gross-cell">
                <strong>¥{{ formatMoney(calcLocalGross(item)) }}</strong>
              </td>
              <td>
                <ElInputNumber
                  v-model="item.social_security_amount"
                  size="small"
                  :min="0"
                  :step="50"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input-sm"
                  @change="saveRow(item)"
                />
              </td>
              <td>
                <ElPopover trigger="hover" placement="top" :width="290">
                  <template #reference>
                    <div class="tax-cell">
                      <ElInputNumber
                        v-model="item.income_tax_amount"
                        size="small"
                        :min="0"
                        :step="10"
                        :precision="2"
                        controls-position="right"
                        :disabled="!canManage || isLocked"
                        class="num-input-sm"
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
                      个人所得税明细（{{ item.manual_income_tax ? '已手填覆盖' : '累计预扣法自动算' }}）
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
                    <div v-else>保存或刷新后按累计预扣法自动计算，也可按扣缴端直接手改。</div>
                  </div>
                </ElPopover>
              </td>
              <td>
                <ElInputNumber
                  v-model="item.post_tax_deduction"
                  size="small"
                  :min="0"
                  :step="50"
                  :precision="2"
                  controls-position="right"
                  :disabled="!canManage || isLocked"
                  class="num-input-sm"
                  @change="saveRow(item)"
                />
              </td>
              <td>
                <ElInput
                  v-model="item.remark"
                  size="small"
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
    </section>

    <AttendanceDeductionRuleDialog v-model="ruleDialog" @saved="loadPayroll" />
    <AttendanceRuleScheduleDialog v-model="scheduleDialog" :month="month" @saved="loadPayroll" />
    <SocialSecurityDialog v-model="ssDialog" @saved="loadPayroll" />
  </div>
</template>

<style scoped lang="scss">
.pr-page.erp-glass-list {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 10px;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  font-size: 13px;
}

.pr-header.erp-list-filter {
  flex: none;
  padding: 10px 16px 12px;
}

.pr-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.pr-title-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.pr-title-left h1 {
  margin: 0;
  font-size: 26px !important;
  line-height: 34px !important;
  font-weight: 700;
}

.pay-date-badge {
  font-size: 12px;
  color: #0f766e;
  background: #f0fdfa;
  border: 1px solid #99f6e4;
  padding: 2px 8px;
  border-radius: 999px;
}

.pr-stats {
  display: flex;
  align-items: center;
  padding: 8px 0;
  border-radius: 12px;
  border: 1px solid var(--erp-stat-border);
  background: var(--erp-stat-background);
  box-shadow: var(--erp-stat-shadow);
  flex-wrap: wrap;
}

.pr-stat {
  padding: 0 12px;
  border-right: 1px solid var(--erp-stat-divider);
}

.pr-stat:last-child {
  border-right: 0;
}

.pr-stat span {
  display: block;
  font-size: 11px;
  color: var(--erp-color-text-secondary);
}

.pr-stat strong {
  font-size: 16px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.pr-stat strong em {
  font-style: normal;
  font-size: 11px;
  font-weight: 400;
  margin-left: 2px;
}

.pr-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}

.pr-month { width: 140px; }
.pr-dept { width: 160px; }
.pr-search { width: 150px; }

.pr-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  flex-wrap: wrap;
}

.pr-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.pr-body.erp-list-data {
  flex: 1;
  min-height: 0;
  padding: 0 16px 12px;
  display: flex;
  flex-direction: column;
}

.pr-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  border: 1px solid var(--erp-color-border);
  border-radius: 8px;
  background: #fff;
}

.pr-table {
  border-collapse: separate;
  border-spacing: 0;
  width: max-content;
  min-width: 100%;
  font-size: 12px;
}

.pr-table th,
.pr-table td {
  padding: 6px 6px;
  border-right: 1px solid #eef0f4;
  border-bottom: 1px solid #eef0f4;
  background: #fff;
  vertical-align: middle;
  white-space: nowrap;
}

.pr-table thead th {
  position: sticky;
  top: 0;
  z-index: 3;
  background: #f8fafc;
  font-weight: 600;
  color: #334155;
  text-align: center;
}

.sticky-left {
  position: sticky;
  left: 0;
  z-index: 4;
  box-shadow: 2px 0 4px rgba(15, 23, 42, 0.05);
}

.sticky-right {
  position: sticky;
  right: 0;
  z-index: 4;
  box-shadow: -2px 0 4px rgba(15, 23, 42, 0.05);
}

.pr-table thead th.sticky-left,
.pr-table thead th.sticky-right {
  z-index: 5;
}

.emp-name {
  font-weight: 600;
  color: #0f172a;
}

.emp-dept {
  font-size: 10px;
  color: #64748b;
  max-width: 130px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.att-days {
  font-weight: 500;
  color: #1e293b;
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
  background: #fef2f2;
  color: #dc2626;
}

.tag-amber {
  font-size: 10px;
  padding: 0 4px;
  border-radius: 3px;
  background: #fffbeb;
  color: #b45309;
}

.num-input { width: 104px; }
.num-input-sm { width: 96px; }

.highlight-piece :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px #f59e0b inset;
  background: #fffbeb;
}

.net-cell {
  text-align: right;
  font-size: 13px;
  color: #047857;
  font-variant-numeric: tabular-nums;
  padding-right: 12px !important;
}

.ded-pop {
  font-size: 12px;
  line-height: 1.7;
  color: #334155;
}

.ded-title {
  font-weight: 600;
  margin-bottom: 4px;
  color: #0f172a;
}

.pr-empty {
  padding: 64px 20px;
  text-align: center;
  color: #64748b;
}

.pr-sub-tip {
  font-size: 12px;
  color: #94a3b8;
}

.txt-green { color: #047857; }
.txt-red { color: #dc2626; }
.txt-blue { color: #2563eb; }
.gross-cell { text-align: right; font-variant-numeric: tabular-nums; color: #1e293b; }
.tax-cell { display: flex; align-items: center; gap: 4px; }
.tax-reset-btn {
  flex: none;
  padding: 2px 5px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  background: #f8fafc;
  color: #2563eb;
  font-size: 11px;
  cursor: pointer;
}
.tax-reset-btn:hover { background: #eff6ff; }

.pr-section-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 20px;
  min-width: 0;
}
.pr-section-heading h1 {
  margin: 0;
  font-size: 28px !important;
  line-height: 36px;
}
.pr-section-tabs { min-width: 0; --el-tabs-header-height: 32px; }
.pr-section-tabs :deep(.el-tabs__header) { margin: 0; }
.pr-section-tabs :deep(.el-tabs__nav-wrap) { margin: 0; }
.pr-section-tabs :deep(.el-tabs__nav-wrap::after),
.pr-section-tabs :deep(.el-tabs__content) { display: none; }
.pr-section-tabs :deep(.el-tabs__item) { padding: 0 12px; font-size: 13px; }
.pr-section-tabs :deep(.el-tabs__item.is-active) { font-weight: 600; }
</style>
