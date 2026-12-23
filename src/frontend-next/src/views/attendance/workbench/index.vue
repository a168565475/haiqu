<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import ListSearch from '@/components/list/list-search.vue';
import type { WorkbenchEmployeeRow } from '@/types/attendance';
import AttendanceEmploymentRosterDialog from '../AttendanceEmploymentRosterDialog.vue';
import DepartmentLayout from '../components/department-layout.vue';
import ConfigDialog from './modules/config-dialog.vue';
import DayDialog from './modules/day-dialog.vue';
import DetailTable from './modules/detail-table.vue';
import EventDialog from './modules/event-dialog.vue';
import MarkLegend from './modules/mark-legend.vue';
import MonthNotice from './modules/month-notice.vue';
import MonthTable from './modules/month-table.vue';
import SalaryDialog from './modules/salary-dialog.vue';
import ScheduleDialog from './modules/schedule/schedule-dialog.vue';
import type { DayTarget } from './use-day-form';
import { useMatrix } from './use-matrix';
import { useMonthActions } from './use-month-actions';

const state = useMatrix();
const {
  canView,
  canWrite,
  canSchedule,
  canSeePay,
  month,
  isPastMonth,
  department,
  keyword,
  onlyAbnormal,
  includeEmpty,
  factoryOnly,
  matrix,
  loading,
  errorMessage,
  hasFilters,
  departmentOptions,
  visibleEmployees,
  departmentLabel,
  summary,
  dayColumns,
  detailRows,
  monthlyEventRows,
  loadMatrix,
  applySearch,
  resetFilters
} = state;
const {
  syncing,
  submittingMonth,
  exporting,
  syncReceipt,
  syncEmployees,
  canSubmit,
  triggerQuickSync,
  triggerMonthSubmission,
  exportExcel
} = useMonthActions(state);

const viewMode = ref<'monthly' | 'list'>('monthly');
const rosterDialog = ref(false);
const eventLogDialog = ref(false);
const scheduleDialog = ref(false);
const configDialog = ref(false);
const cellDialog = ref(false);
const salaryDialogOpen = ref(false);
const dayTarget = ref<DayTarget | null>(null);
const salaryUserId = ref('');

const shownMonth = computed(() => matrix.value?.month || month.value);
const salaryEmployee = computed(() => {
  if (!canSeePay.value) return null;
  return matrix.value?.employees.find(emp => emp.user_id === salaryUserId.value) ?? null;
});
const submitted = computed(() => Boolean(matrix.value?.submission?.submitted));
const syncLabel = computed(() => {
  if (syncing.value) return '同步中…';
  return syncEmployees.value ? '同步考勤和员工' : '同步考勤';
});

function openCellDialog(emp: WorkbenchEmployeeRow, ymd: string) {
  dayTarget.value = { emp, ymd };
  cellDialog.value = true;
}

function openSalaryDialog(emp: WorkbenchEmployeeRow) {
  salaryUserId.value = emp.user_id;
  salaryDialogOpen.value = true;
}

watch([month, canView], () => {
  cellDialog.value = false;
  salaryDialogOpen.value = false;
});
</script>

<template>
  <ListPage title="考勤月表">
    <template v-if="canView" #filters>
      <ListFilters label="筛选考勤" @search="applySearch" @reset="resetFilters">
        <ElDatePicker
          v-model="month"
          class="!w-144px"
          type="month"
          format="YYYY 年 MM 月"
          value-format="YYYY-MM"
          :clearable="false"
          :editable="false"
          aria-label="考勤月份"
          :disabled="syncing"
        />
        <ListSearch
          v-model="keyword"
          label="搜索姓名、部门或车间"
          placeholder="搜索姓名、部门或车间"
          @search="applySearch"
        />
        <ElCheckbox v-model="factoryOnly" class="!mr-0">仅工厂部门</ElCheckbox>
        <ElCheckbox v-model="onlyAbnormal" class="!mr-0">仅看异常</ElCheckbox>
        <ElCheckbox v-model="includeEmpty" class="!mr-0">含无打卡</ElCheckbox>
      </ListFilters>
    </template>

    <template v-if="canView" #actions>
      <ElRadioGroup v-model="viewMode" aria-label="考勤视图">
        <ElRadioButton value="monthly">月表视图</ElRadioButton>
        <ElRadioButton value="list">明细列表</ElRadioButton>
      </ElRadioGroup>
      <div class="month-actions">
        <ElButton v-if="canWrite" @click="rosterDialog = true">在职/离职管理</ElButton>
        <ElButton @click="eventLogDialog = true">
          本月事件记录{{ monthlyEventRows.length ? ` (${monthlyEventRows.length})` : '' }}
        </ElButton>
        <ElButton v-if="canSchedule" @click="scheduleDialog = true">月度排班/节假日</ElButton>
        <ElButton v-if="canSeePay && canWrite" :disabled="loading || !matrix?.config" @click="configDialog = true">
          同步与推送设置
        </ElButton>
        <ElButton :loading="exporting" :disabled="loading || !visibleEmployees.length" @click="exportExcel">
          导出 Excel
        </ElButton>
        <ElButton
          v-if="canSubmit && matrix?.has_data && !submitted"
          type="success"
          :loading="submittingMonth"
          :disabled="loading || syncing"
          @click="triggerMonthSubmission('SUBMIT')"
        >
          提交考勤给财务
        </ElButton>
        <ElButton
          v-if="canSubmit && submitted"
          type="warning"
          plain
          :loading="submittingMonth"
          :disabled="loading || syncing"
          @click="triggerMonthSubmission('RECALL')"
        >
          撤回重核
        </ElButton>
        <ElButton
          v-if="canWrite"
          type="primary"
          :loading="syncing"
          :disabled="loading || !matrix"
          @click="triggerQuickSync"
        >
          {{ syncLabel }}
        </ElButton>
      </div>
    </template>

    <template v-if="canView" #notice>
      <MonthNotice
        :matrix="matrix"
        :summary="summary"
        :is-past-month="isPastMonth"
        :can-see-pay="canSeePay"
        :receipt="syncReceipt"
        @close-receipt="syncReceipt = null"
      />
    </template>

    <p v-if="!canView" class="px-20px pb-20px text-danger" role="alert">
      当前账号无权查看考勤，请联系管理员核对考勤权限与员工状态。
    </p>
    <DepartmentLayout v-else v-model="department" :options="departmentOptions">
      <div class="month-body min-h-0 flex-col flex-1">
        <p v-if="loading && !matrix" class="state" role="status">正在加载 {{ month }} 考勤月表…</p>
        <p v-else-if="errorMessage" class="state text-danger" role="alert">
          {{ errorMessage }}
          <ElButton link type="primary" @click="loadMatrix">重新加载</ElButton>
        </p>
        <DetailTable
          v-else-if="viewMode === 'list'"
          :rows="detailRows"
          :loading="loading"
          :empty-text="`${departmentLabel || '当前筛选条件下'}暂无明细记录。`"
          :can-write="canWrite"
          @open-day="openCellDialog"
        />
        <template v-else-if="visibleEmployees.length">
          <MonthTable
            v-loading="loading"
            :employees="visibleEmployees"
            :columns="dayColumns"
            :can-see-pay="canSeePay"
            :can-write="canWrite"
            :busy="loading"
            @open-day="openCellDialog"
            @open-salary="openSalaryDialog"
          />
          <MarkLegend :can-see-pay="canSeePay" />
        </template>
        <p v-else-if="hasFilters" class="state">
          {{ departmentLabel }}没有符合条件的考勤记录。
          <ElButton link type="primary" @click="resetFilters">清空筛选</ElButton>
        </p>
        <div v-else class="state">
          <p>{{ month }} 暂无考勤记录。</p>
          <p v-if="matrix?.available_months?.length" class="mt-12px flex flex-wrap items-center justify-center gap-8px">
            <span>已有考勤记录</span>
            <ElButton
              v-for="item in matrix.available_months"
              :key="item"
              class="!ml-0"
              size="small"
              type="primary"
              plain
              @click="month = item"
            >
              查看 {{ item }}
            </ElButton>
          </p>
        </div>
      </div>
    </DepartmentLayout>

    <template v-if="canView">
      <DayDialog v-model="cellDialog" :target="dayTarget" :can-write="canWrite" @changed="loadMatrix" />
      <SalaryDialog
        v-model="salaryDialogOpen"
        :emp="salaryEmployee"
        :month="shownMonth"
        :can-write="canWrite"
        @saved="loadMatrix"
      />
      <EventDialog
        v-model="eventLogDialog"
        :month="shownMonth"
        :rows="monthlyEventRows"
        :can-write="canWrite"
        @open-day="openCellDialog"
      />
      <ConfigDialog v-if="canSeePay && canWrite" v-model="configDialog" :config="matrix?.config" @saved="loadMatrix" />
      <ScheduleDialog v-if="canSchedule" v-model="scheduleDialog" :month="month" @saved="loadMatrix" />
      <AttendanceEmploymentRosterDialog v-if="canWrite" v-model="rosterDialog" @saved="loadMatrix" />
    </template>
  </ListPage>
</template>

<style scoped lang="scss">
.month-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;

  .el-button {
    margin: 0;
  }
}

.state {
  padding: 48px 16px;
  color: var(--erp-color-text-secondary);
  text-align: center;

  &.text-danger {
    color: var(--erp-color-danger);
  }
}
</style>
