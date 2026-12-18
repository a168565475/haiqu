<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import {
  ElButton,
  ElCheckbox,
  ElDatePicker,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
  ElSwitch,
} from 'element-plus'
import EmployeeDirectoryLayout from './EmployeeDirectoryLayout.vue'
import { useEmployeeDepartments } from './useEmployeeDepartments'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { useAuthStore } from '@/stores/auth'
import * as api from '@/api/attendance'
import type { EmployeePayrollProfileListResponse, EmployeePayrollProfileRow, PayType } from '@/types/attendance'
import AttendanceDeductionRuleDialog from '@/views/attendance/AttendanceDeductionRuleDialog.vue'
import SocialSecurityDialog from '@/views/attendance/SocialSecurityDialog.vue'
import { shanghaiDate } from '@/views/attendance/attendancePresentation'

const auth = useAuthStore()
const canView = computed(() => auth.hasPermission('attendance.view_payroll'))
const canManage = computed(() => auth.hasPermission('attendance.manage_payroll'))

const scopes = [
  { key: 'factory', label: '工厂发薪' },
  { key: 'non_factory', label: '非发薪 / 外贸' },
  { key: 'all', label: '全部在职' },
  { key: 'left', label: '已离职' },
] as const
const scope = ref<keyof EmployeePayrollProfileListResponse['counts']>('factory')
const department = defineModel<string>('employeeDepartment', { default: 'all' })
const keyword = ref('')
const appliedSearch = ref('')

const data = shallowRef<EmployeePayrollProfileListResponse | null>(null)
const matchingRows = computed(() => {
  const rows = data.value?.rows ?? []
  const query = appliedSearch.value.toLowerCase()
  if (!query) return rows
  return rows.filter(row =>
    `${row.display_name} ${row.employee_code} ${row.department_name} ${row.workshop_name ?? ''}`.toLowerCase().includes(query),
  )
})
const { options: departmentOptions, activeLabel, visibleRows } = useEmployeeDepartments(
  () => data.value?.department_tree ?? [],
  () => matchingRows.value,
  department,
  () => data.value?.rows ?? [],
)
// 每行保留姓名和标准行高，只有可视区附近及正编辑的行创建表单控件。
const tableScroll = ref<HTMLElement>()
const rowHeight = 40
const bufferRows = 4
const firstRow = ref(0)
const screenRows = ref(0)
const focusedEmployee = ref('')
let resizeObserver: ResizeObserver | undefined

function measureRows() {
  if (tableScroll.value) screenRows.value = Math.ceil(tableScroll.value.clientHeight / rowHeight)
}

function trackScroll() {
  if (tableScroll.value) firstRow.value = Math.floor(tableScroll.value.scrollTop / rowHeight)
}

function showEditors(index: number, employeeId: string) {
  return employeeId === focusedEmployee.value
    || (index >= firstRow.value - bufferRows && index < firstRow.value + screenRows.value + bufferRows)
}

onMounted(() => {
  measureRows()
  if (tableScroll.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(measureRows)
    resizeObserver.observe(tableScroll.value)
  }
})
onBeforeUnmount(() => resizeObserver?.disconnect())
watch([department, appliedSearch, scope], () => {
  if (tableScroll.value) tableScroll.value.scrollTop = 0
  firstRow.value = 0
})

const loading = ref(false)
const saving = ref(false)
const ruleDialog = ref(false)
const ssDialog = ref(false)

// 快捷办理离职弹窗
const leaveDialog = ref(false)
const leaveSaving = ref(false)
const leaveTarget = ref<EmployeePayrollProfileRow | null>(null)
const leaveDate = ref(shanghaiDate())
const syncLeaveToWeCom = ref(true)

function openLeaveDialog(row: EmployeePayrollProfileRow) {
  leaveTarget.value = row
  leaveDate.value = row.left_at || shanghaiDate()
  syncLeaveToWeCom.value = true
  leaveDialog.value = true
}

async function confirmLeave() {
  if (!leaveTarget.value || leaveSaving.value) return
  leaveSaving.value = true
  try {
    const res = await api.updateEmployeeEmploymentStatus(leaveTarget.value.employee_id, {
      action: 'LEAVE',
      left_at: leaveDate.value || shanghaiDate(),
      sync_to_wecom: syncLeaveToWeCom.value,
    })
    const syncNote = res.wecom_sync?.message ? `；${res.wecom_sync.message}` : ''
    if (res.wecom_sync && !res.wecom_sync.synced && !res.wecom_sync.skipped) {
      ElMessage.warning(`已在 ERP 办理离职${syncNote}`)
    } else {
      ElMessage.success(`已为「${leaveTarget.value.display_name}」办理离职${syncNote}`)
    }
    leaveDialog.value = false
    await loadProfiles()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    leaveSaving.value = false
  }
}

async function reinstateEmployee(row: EmployeePayrollProfileRow) {
  try {
    await ElMessageBox.confirm(`确认将「${row.display_name}」恢复为在职状态（并同步尝试启用企业微信账号）吗？`, '恢复在职', { type: 'info' })
  } catch {
    return
  }
  try {
    const res = await api.updateEmployeeEmploymentStatus(row.employee_id, { action: 'REINSTATE', sync_to_wecom: true })
    const syncNote = res.wecom_sync?.message ? `；${res.wecom_sync.message}` : ''
    ElMessage.success(`已恢复「${row.display_name}」为在职${syncNote}`)
    await loadProfiles()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  }
}

interface DraftRow {
  is_factory_payroll: boolean
  pay_type: PayType
  base_salary: number
  full_attendance_bonus: number | null
  social_security_personal: number
  special_additional_deduction: number
  payroll_remark: string
  dirty: boolean
}

const drafts = ref<Record<string, DraftRow>>({})

const dirtyCount = computed(() => Object.values(drafts.value).filter(d => d.dirty).length)

async function loadProfiles() {
  loading.value = true
  try {
    const res = await api.getEmployeePayrollProfiles({ scope: scope.value })
    data.value = res
    if (!departmentOptions.value.some(item => item.id === department.value)) department.value = 'all'
    const nextDrafts: Record<string, DraftRow> = {}
    for (const row of res.rows) {
      nextDrafts[row.employee_id] = {
        is_factory_payroll: row.in_factory,
        pay_type: row.pay_type,
        base_salary: row.base_salary,
        full_attendance_bonus: row.full_attendance_bonus,
        social_security_personal: row.social_security_personal,
        special_additional_deduction: row.special_additional_deduction ?? 0,
        payroll_remark: row.payroll_remark,
        dirty: false,
      }
    }
    drafts.value = nextDrafts
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    loading.value = false
  }
}

function markDirty(row: EmployeePayrollProfileRow) {
  const d = drafts.value[row.employee_id]
  if (d) d.dirty = true
}

function applySearch() {
  appliedSearch.value = keyword.value.trim()
  if (!data.value && !loading.value) void loadProfiles()
}

async function saveAllDirty() {
  if (!canManage.value || saving.value) return
  const payloadItems = (data.value?.rows ?? []).flatMap(row => {
    const d = drafts.value[row.employee_id]
    if (!d?.dirty) return []
    return [{
      employee_id: row.employee_id,
      is_factory_payroll: d.is_factory_payroll,
      pay_type: d.pay_type,
      base_salary: Number(d.base_salary || 0),
      full_attendance_bonus: d.full_attendance_bonus === null || d.full_attendance_bonus === undefined ? null : Number(d.full_attendance_bonus),
      ...(d.social_security_personal != null && d.social_security_personal !== row.social_security_personal
        ? { social_security_personal: d.social_security_personal } : {}),
      special_additional_deduction: Number(d.special_additional_deduction || 0),
      payroll_remark: d.payroll_remark.trim(),
    }]
  })
  if (!payloadItems.length) {
    ElMessage.info('暂无修改需要保存')
    return
  }
  saving.value = true
  try {
    const res = await api.bulkSaveEmployeePayrollProfiles(payloadItems)
    ElMessage.success(`已保存 ${res.saved} 位员工的工厂薪资档案`)
    await loadProfiles()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    saving.value = false
  }
}

watch([scope, canView], () => {
  if (canView.value) void loadProfiles()
  else {
    data.value = null
    drafts.value = {}
  }
}, { immediate: true })
</script>

<template>
  <p v-if="!canView" role="alert">当前账号无权查看薪资档案。</p>
  <div v-else class="fp-panel erp-glass-list">
    <section v-glass-spotlight class="erp-list-filter">
      <header class="erp-list-heading">
        <slot name="employeeHeading"><h1>薪资档案</h1></slot>
        <div v-if="canManage" class="fp-actions">
          <ElButton class="erp-button-motion" @click="ssDialog = true">社保与个税</ElButton>
          <ElButton class="erp-button-motion" @click="ruleDialog = true">扣款与部门规则</ElButton>
          <ElButton
            class="erp-button-motion"
            type="primary"
            :loading="saving"
            :disabled="dirtyCount === 0"
            @click="saveAllDirty"
          >
            保存全部修改{{ dirtyCount > 0 ? ` (${dirtyCount})` : '' }}
          </ElButton>
        </div>
      </header>
      <div class="erp-list-filters">
        <ElInput
          v-model="keyword"
          clearable
          aria-label="搜索薪资档案"
          placeholder="姓名、编码、部门或车间"
          class="fp-search"
          @keyup.enter="applySearch"
          @clear="applySearch"
        />
        <ElButton class="erp-button-motion" @click="applySearch">查询</ElButton>
        <span class="fp-tip">外贸、中台及不打卡人员默认不纳入工厂发薪。发薪设置不影响 ERP 权限。</span>
      </div>
    </section>

    <EmployeeDirectoryLayout v-model="department" :options="departmentOptions">
      <section class="erp-list-data">
        <div class="erp-list-toolbar">
          <nav class="erp-list-tabs" aria-label="发薪范围">
            <button
              v-for="item in scopes"
              :key="item.key"
              type="button"
              :class="{ active: scope === item.key }"
              :aria-label="data ? `${item.label}，${data.counts[item.key]} 人` : item.label"
              :aria-pressed="scope === item.key"
              @click="scope = item.key"
            >
              {{ item.label }}<span v-if="data" class="fp-count">{{ data.counts[item.key] }}</span>
            </button>
          </nav>
          <span v-if="data" class="fp-tip">全勤奖留空时按全厂标准 {{ data.default_full_attendance_bonus }} 元/月计算</span>
        </div>
        <div class="erp-list-table-frame">
          <div ref="tableScroll" class="erp-list-table-scroll" :aria-busy="loading" @scroll.passive="trackScroll">
            <table class="fp-table erp-list-native-table erp-list-native-table--nowrap erp-table-editor" aria-label="工厂薪资档案">
              <colgroup>
                <col :style="{ width: scope === 'left' ? '106px' : '76px' }" />
                <col style="width: 84px" />
                <col style="width: 112px" />
                <col style="width: 142px" />
                <col style="width: 134px" />
                <col style="width: 134px" />
                <col style="width: 134px" />
                <col style="width: 100px" />
                <col v-if="canManage" style="width: 68px" />
              </colgroup>
              <thead>
                <tr>
                  <th class="fp-name">姓名</th>
                  <th class="center">纳入工厂发薪</th>
                  <th>计薪方式</th>
                  <th class="center">基础工资（元）</th>
                  <th class="center">全勤奖标准（元）</th>
                  <th class="center">个人社保（元）</th>
                  <th class="center">专项附加扣除（元/月）</th>
                  <th>发薪备注</th>
                  <th v-if="canManage" class="center scroll-actions-cell">状态操作</th>
                </tr>
              </thead>
              <tbody v-if="loading || !visibleRows.length">
                <tr><td class="empty" :colspan="canManage ? 9 : 8" role="status">
                  {{ loading ? '正在加载员工薪资档案…' : (activeLabel || '当前筛选下') + '暂无员工记录。' }}
                </td></tr>
              </tbody>
              <tbody v-else>
                <tr
                  v-for="(row, index) in visibleRows"
                  :key="row.employee_id"
                  @focusin="focusedEmployee = row.employee_id"
                  @focusout="focusedEmployee = ''"
                  :class="{ 'is-selected': drafts[row.employee_id]?.dirty }"
                >
                  <td class="fp-name" :title="row.display_name">
                    {{ row.display_name }}
                    <div v-if="row.left_at" class="left-tag">离职 {{ row.left_at }}</div>
                  </td>
                  <template v-if="showEditors(index, row.employee_id)">
                    <td class="center">
                      <ElSwitch
                        v-if="drafts[row.employee_id]"
                        v-model="drafts[row.employee_id]!.is_factory_payroll"
                        :aria-label="row.display_name + '纳入工厂发薪'"
                        :disabled="!canManage"
                        @change="markDirty(row)"
                      />
                    </td>
                    <td class="fp-editor">
                      <ElSelect
                        v-if="drafts[row.employee_id]"
                        v-model="drafts[row.employee_id]!.pay_type"
                        :aria-label="row.display_name + '计薪方式'"
                        :disabled="!canManage"
                        @change="markDirty(row)"
                      >
                        <ElOption label="计时" value="HOURLY" />
                        <ElOption label="计件" value="PIECE" />
                        <ElOption label="计时+计件" value="MIXED" />
                      </ElSelect>
                    </td>
                    <td class="fp-editor">
                      <ElInputNumber
                        v-if="drafts[row.employee_id]"
                        v-model="drafts[row.employee_id]!.base_salary"
                        :aria-label="row.display_name + '基础工资（元）'"
                        :min="0"
                        :step="100"
                        :precision="2"
                        :disabled="!canManage"
                        @change="markDirty(row)"
                      />
                    </td>
                    <td class="fp-editor">
                      <ElInputNumber
                        v-if="drafts[row.employee_id]"
                        v-model="drafts[row.employee_id]!.full_attendance_bonus"
                        :aria-label="row.display_name + '全勤奖标准（元）'"
                        :min="0"
                        :step="50"
                        :precision="2"
                        placeholder="默认全厂"
                        :disabled="!canManage"
                        @change="markDirty(row)"
                      />
                    </td>
                    <td class="fp-editor">
                      <ElInputNumber
                        v-if="drafts[row.employee_id]"
                        v-model="drafts[row.employee_id]!.social_security_personal"
                        :aria-label="row.display_name + '个人社保（元）'"
                        :value-on-clear="row.social_security_personal"
                        :min="0"
                        :step="50"
                        :precision="2"
                        :disabled="!canManage"
                        @change="markDirty(row)"
                      />
                    </td>
                    <td class="fp-editor">
                      <ElInputNumber
                        v-if="drafts[row.employee_id]"
                        v-model="drafts[row.employee_id]!.special_additional_deduction"
                        :aria-label="row.display_name + '专项附加扣除（元/月）'"
                        :min="0"
                        :step="500"
                        :precision="2"
                        placeholder="0.00"
                        :disabled="!canManage"
                        @change="markDirty(row)"
                      />
                    </td>
                    <td class="fp-editor">
                      <ElInput
                        v-if="drafts[row.employee_id]"
                        v-model="drafts[row.employee_id]!.payroll_remark"
                        :aria-label="row.display_name + '发薪备注'"
                        maxlength="250"
                        placeholder="岗位或备注"
                        :disabled="!canManage"
                        @input="markDirty(row)"
                      />
                    </td>
                    <td v-if="canManage" class="center scroll-actions-cell">
                      <ElButton
                        v-if="scope !== 'left'"
                        link
                        type="danger"
                        @click="openLeaveDialog(row)"
                      >
                        办理离职
                      </ElButton>
                      <ElButton
                        v-else
                        link
                        type="primary"
                        @click="reinstateEmployee(row)"
                      >
                        恢复在职
                      </ElButton>
                    </td>
                  </template>
                  <td v-else :colspan="canManage ? 8 : 7" aria-hidden="true"></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </EmployeeDirectoryLayout>

    <AppWindowDialog
      v-model="leaveDialog"
      :title="`办理离职 · ${leaveTarget?.display_name || ''}`"
      :width="460"
      height="auto"
    >
      <div class="leave-body">
        <p>离职日之后，企业微信未打卡记录<strong>不再计入旷工</strong>。从次月起，考勤月表和工资表不再显示该员工，历史记录保留。</p>
        <label class="leave-field">
          <span>离职日期（最后工作日）</span>
          <ElDatePicker
            v-model="leaveDate"
            type="date"
            value-format="YYYY-MM-DD"
            :clearable="false"
            style="width: 100%"
          />
        </label>
        <ElCheckbox v-model="syncLeaveToWeCom">
          同步禁用企业微信账号（停止打卡与登录）
        </ElCheckbox>
      </div>
      <template #footer>
        <ElButton @click="leaveDialog = false">取消</ElButton>
        <ElButton type="danger" :loading="leaveSaving" @click="confirmLeave">确认离职</ElButton>
      </template>
    </AppWindowDialog>

    <AttendanceDeductionRuleDialog v-model="ruleDialog" @saved="loadProfiles" />
    <SocialSecurityDialog v-model="ssDialog" @saved="loadProfiles" />
  </div>
</template>

<style scoped>
.fp-panel .erp-list-heading {
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 14px;
}

.fp-actions,
.fp-panel .erp-list-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
}

.fp-panel .erp-list-filter { padding-bottom: 14px; }
.fp-search { width: 250px; }
.fp-tip {
  margin-left: auto;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}

.fp-panel .erp-list-data { padding-bottom: var(--erp-space-3); }
.fp-panel .erp-list-tabs { max-width: 100%; }
.fp-panel .erp-list-tabs button { font: 13px var(--erp-font-body); }
.fp-count {
  margin-left: 6px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.fp-panel .erp-list-table-scroll { overscroll-behavior: contain; scrollbar-width: thin; }
.fp-table .fp-name { position: sticky; left: 0; z-index: 1; }
.fp-table th.fp-name { z-index: 3; }
.fp-table th { font-weight: 600; }
.fp-table .fp-editor { padding-inline: 8px; }
.fp-editor .el-input-number { width: 100%; font-variant-numeric: tabular-nums; }
.fp-editor :deep(.el-input-number__decrease),
.fp-editor :deep(.el-input-number__increase) {
  inset-block: 0;
  border-block: 1px solid transparent;
  background-clip: padding-box;
}
.fp-table .scroll-actions-cell .el-button { height: 32px; font-size: 12px; }
.left-tag { font-size: 11px; line-height: 16px; color: var(--erp-color-danger); }

@media (max-width: 1540px) {
  .fp-panel .fp-table :is(th, td) { padding-inline: 4px; }
  .fp-editor :deep(.el-input-number .el-input__wrapper) { padding-inline: 36px; }
  .fp-editor :deep(.el-select__wrapper),
  .fp-editor > .el-input :deep(.el-input__wrapper) { padding-inline: 6px; }
}

.leave-body,
.leave-field {
  display: flex;
  flex-direction: column;
  gap: 14px;
  color: var(--erp-color-text-primary);
  font-size: 13px;
  line-height: 20px;
}
.leave-body p { margin: 0; color: var(--erp-color-text-secondary); }
.leave-body strong { color: var(--erp-color-danger); }
.leave-field { gap: 6px; }
.leave-body :deep(.el-checkbox__label) { white-space: normal; }
</style>
