<script setup lang="ts">
import { ref, watch } from 'vue'
import {
  ElButton,
  ElCheckbox,
  ElDatePicker,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElRadioButton,
  ElRadioGroup,
} from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import * as api from '@/api/attendance'
import type { EmploymentRosterRow } from '@/api/attendance'
import { compareEmployees } from '@/views/employees/useEmployeeDepartments'
import { shanghaiDate } from './attendancePresentation'

const modelValue = defineModel<boolean>({ required: true })
const emit = defineEmits<{ saved: [] }>()

const scope = ref<'active' | 'left'>('active')
const keyword = ref('')
const loading = ref(false)
const counts = ref({ active: 0, left: 0 })
const rows = ref<EmploymentRosterRow[]>([])

// 办理离职二级确认弹窗
const leaveDialog = ref(false)
const leaveSaving = ref(false)
const leaveTarget = ref<EmploymentRosterRow | null>(null)
const leaveDate = ref(shanghaiDate())
const syncLeaveToWeCom = ref(true)

async function loadRoster() {
  loading.value = true
  try {
    const res = await api.getEmploymentRoster({
      scope: scope.value,
      ...(keyword.value.trim() ? { search: keyword.value.trim() } : {}),
    })
    counts.value = res.counts
    rows.value = [...res.rows].sort(compareEmployees)
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    loading.value = false
  }
}

function openLeaveDialog(row: EmploymentRosterRow) {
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
    emit('saved')
    await loadRoster()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  } finally {
    leaveSaving.value = false
  }
}

async function reinstateEmployee(row: EmploymentRosterRow) {
  try {
    await ElMessageBox.confirm(
      `确认将「${row.display_name}」恢复为在职状态（并同步尝试启用企业微信账号）吗？`,
      '恢复在职',
      { type: 'info' },
    )
  } catch {
    return
  }
  try {
    const res = await api.updateEmployeeEmploymentStatus(row.employee_id, {
      action: 'REINSTATE',
      sync_to_wecom: true,
    })
    const syncNote = res.wecom_sync?.message ? `；${res.wecom_sync.message}` : ''
    ElMessage.success(`已恢复「${row.display_name}」为在职${syncNote}`)
    emit('saved')
    await loadRoster()
  } catch (error) {
    ElMessage.error(api.workbenchError(error))
  }
}

watch(modelValue, (open) => {
  if (open) void loadRoster()
})
watch(scope, () => {
  if (modelValue.value) void loadRoster()
})
</script>

<template>
  <AppWindowDialog
    v-model="modelValue"
    title="在职 / 离职管理（考勤与企微同步）"
    :width="720"
    height="auto"
  >
    <div class="roster-wrap">
      <div class="roster-bar">
        <ElRadioGroup v-model="scope" size="small">
          <ElRadioButton value="active">在职人员（{{ counts.active }}）</ElRadioButton>
          <ElRadioButton value="left">已离职（{{ counts.left }}）</ElRadioButton>
        </ElRadioGroup>
        <ElInput
          v-model="keyword"
          size="small"
          clearable
          placeholder="搜索姓名或部门"
          style="width: 200px"
          @keyup.enter="loadRoster"
          @clear="loadRoster"
        />
        <ElButton size="small" @click="loadRoster">查询</ElButton>
      </div>

      <div class="roster-tip">
        办理离职后，离职日期之后的未打卡记录不再计入旷工，且可同步禁用企业微信账号（本页面不含薪资与账号权限信息）。
      </div>

      <div class="roster-table-wrap">
        <table class="roster-table">
          <thead>
            <tr>
              <th>姓名</th>
              <th>部门</th>
              <th>状态 / 离职日期</th>
              <th style="width: 110px; text-align: center">操作</th>
            </tr>
          </thead>
          <tbody v-if="!loading && rows.length">
            <tr v-for="row in rows" :key="row.employee_id">
              <td><strong>{{ row.display_name }}</strong></td>
              <td>{{ row.department_name || '—' }}</td>
              <td>
                <span v-if="row.status === 'ACTIVE'" class="txt-green">在职</span>
                <span v-else class="txt-red">已离职（{{ row.left_at || '—' }}）</span>
              </td>
              <td style="text-align: center">
                <ElButton
                  v-if="row.status === 'ACTIVE'"
                  link
                  type="danger"
                  size="small"
                  @click="openLeaveDialog(row)"
                >
                  办理离职
                </ElButton>
                <ElButton
                  v-else
                  link
                  type="primary"
                  size="small"
                  @click="reinstateEmployee(row)"
                >
                  恢复在职
                </ElButton>
              </td>
            </tr>
          </tbody>
          <tbody v-else>
            <tr>
              <td colspan="4" class="roster-empty">{{ loading ? '加载中…' : '暂无匹配员工' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <template #footer>
      <ElButton @click="modelValue = false">关闭</ElButton>
    </template>
  </AppWindowDialog>

  <AppWindowDialog
    v-model="leaveDialog"
    :title="`办理离职 · ${leaveTarget?.display_name || ''}`"
    :width="440"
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
</template>

<style scoped>
.roster-wrap { display: flex; flex-direction: column; gap: 10px; }
.roster-bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.roster-tip { font-size: 12px; color: var(--erp-color-text-secondary); }
.roster-table-wrap { max-height: 420px; overflow: auto; border: 1px solid var(--erp-color-border-subtle); border-radius: 8px; }
.roster-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.roster-table th, .roster-table td { padding: 8px 10px; border-bottom: 1px solid var(--erp-color-border-subtle); text-align: left; }
.roster-table th { position: sticky; top: 0; background: var(--erp-color-surface-subtle, #f8fafc); font-weight: 600; }
.roster-empty { text-align: center !important; color: var(--erp-color-text-secondary); padding: 28px 0 !important; }
.txt-green { color: var(--erp-color-success); }
.txt-red { color: var(--erp-color-danger); }
.leave-body, .leave-field { display: flex; flex-direction: column; gap: 12px; font-size: 13px; }
.leave-body p { margin: 0; color: var(--erp-color-text-secondary); }
.leave-body strong { color: var(--erp-color-danger); }
.leave-field { gap: 6px; }
</style>
