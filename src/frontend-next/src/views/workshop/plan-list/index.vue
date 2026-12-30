<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Refresh } from '@element-plus/icons-vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import EmployeeAssignmentsDialog from '@/components/workshop/EmployeeAssignmentsDialog.vue';
import ListPage from '@/components/list/list-page.vue';
import ListTable from '@/components/list/list-table.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import AssemblyFinishedReceiptDialog from '@/views/inventory/AssemblyFinishedReceiptDialog.vue';
import WageSchemeDetailDialog from '@/views/workshop/wage-schemes/WageSchemeDetailDialog.vue';
import EmployeeRoster from '../employee-roster/index.vue';
import GuideEntry from '../guide/guide-entry.vue';
import type { GuideTopic } from '../guide/guide-topics';
import WorkshopPlanTaskActions from '../WorkshopPlanTaskActions.vue';
import ColorCell from './modules/color-cell.vue';
import PlanFilters from './modules/plan-filters.vue';
import { taskJobStatus, taskProgress, taskWage, taskWageStatus } from './plan-status';
import { useFinishedReceipt } from './use-finished-receipt';
import { usePendingReceipt } from './use-pending-receipt';
import { usePlanAccess } from './use-plan-access';
import { usePlanActions } from './use-plan-actions';
import { usePlanList } from './use-plan-list';
import { usePlanReceipts } from './use-plan-receipts';

/** 点了引导才加载 */
const FinishedGuide = defineAsyncComponent(() => import('./finished-guide.vue'));

/** 金工、裁剪、车缝、装配计划共用本页，车间由路由名决定 */
const route = useRoute();
const router = useRouter();
const access = usePlanAccess();
const pending = usePendingReceipt();
const { owned } = pending;

const list = usePlanList(owned);
const {
  config,
  activePlanName,
  planCategories,
  availablePlanTabs,
  tasks,
  wageStatuses,
  loading,
  total,
  page,
  pageSize,
  search,
  dateRange,
  lateOnly,
  searchConditions,
  errorMessage,
  wageStatusError,
  assignmentsOpen,
  load,
  apply,
  reset,
  changeLateOnly,
  changePage,
  changePageSize,
  changePlan
} = list;

const { finishedReceiptPlanId, receiptSubmitted, guiding, closeGuide, closeFinishedReceipt } = useFinishedReceipt(
  config,
  access.canReceiveFinished
);
const finishedReceipt = ref<InstanceType<typeof AssemblyFinishedReceiptDialog>>();
const receipts = usePlanReceipts(pending, config, finishedReceiptPlanId);
const { wageDetailVisible, wageDetailSchemeId, actionsForTask } = usePlanActions(list, access, receipts);
const { canViewWorkReport } = access;
const guides = computed(() => {
  const topics: GuideTopic[] = [];
  if (access.canCreateWorkReport.value) topics.push('report');
  if (access.canCreateMaterialIssue.value) topics.push('issue');
  const assembly = config.value.category === 'ASSEMBLY';
  if (assembly && access.canReceiveFinished.value) topics.push('finished');
  if (!assembly && access.canReceiveSemi.value) topics.push('semi');
  return topics;
});

/** 点了引导才加载 */
const AssignGuide = defineAsyncComponent(() => import('./assign-guide.vue'));
const assignments = ref<InstanceType<typeof EmployeeAssignmentsDialog>>();
const assignGuiding = ref(false);
const rosterOpen = ref(false);
const canAssign = computed(() =>
  Boolean(canViewWorkReport.value && planCategories.value?.includes(config.value.category))
);
const extraGuides = computed(() => (canAssign.value ? [{ key: 'assign', title: '教我派工' }] : []));

function startAssignGuide() {
  assignGuiding.value = true;
  assignmentsOpen.value = true;
}
watch(assignmentsOpen, open => {
  if (!open) assignGuiding.value = false;
});

const wageSource = computed(() => ({ statuses: wageStatuses.value, failed: Boolean(wageStatusError.value) }));
</script>

<template>
  <ListPage title="作业计划" :data-testid="`workshop-plan-${config.category.toLowerCase()}`">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="load">刷新</ElButton>
      <GuideEntry v-if="access.canCreateWageScheme.value" :topics="['wage']" :category="config.category" />
      <GuideEntry :topics="guides" :category="config.category" :extras="extraGuides" @extra="startAssignGuide" />
      <ElButton v-if="access.canViewEmployees.value" data-testid="manage-employees" @click="rosterOpen = true">
        员工管理
      </ElButton>
      <ElButton
        v-if="canViewWorkReport && planCategories?.includes(config.category)"
        type="primary"
        @click="assignmentsOpen = true"
      >
        员工派工
      </ElButton>
    </template>

    <template #notice>
      <ElAlert
        v-if="route.query.schedule_id"
        class="shrink-0"
        type="info"
        :closable="false"
        show-icon
        title="已从主计划带入筛选上下文"
      >
        <ElButton link type="primary" @click="router.replace({ path: route.path })">清除筛选</ElButton>
      </ElAlert>
      <ElAlert
        v-if="wageStatusError && !errorMessage"
        class="shrink-0"
        type="warning"
        :closable="false"
        show-icon
        :title="wageStatusError"
      >
        <ElButton link type="primary" @click="load">重试</ElButton>
      </ElAlert>
    </template>

    <template #filters>
      <PlanFilters
        v-model:search="search"
        v-model:date-range="dateRange"
        :tabs="availablePlanTabs"
        :active-tab="activePlanName"
        :date-label="config.date.replace('日期', '时间')"
        :before-leave="changePlan"
        :search-conditions="searchConditions"
        :late-only="lateOnly"
        @search="apply"
        @reset="reset"
        @change-late="changeLateOnly"
      />
    </template>

    <ListTable
      class="is-two-line"
      :rows="tasks"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :loading="loading"
      :error="errorMessage"
      error-title="作业计划加载失败"
      @retry="load"
      @update:page="changePage"
      @update:page-size="changePageSize"
    >
      <ElTableColumn label="生产任务单号" min-width="116" fixed="left" show-overflow-tooltip>
        <template #default="{ row }">
          <strong class="font-500">{{ row.taskNumber }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="schedules" label="排产单号" min-width="128" show-overflow-tooltip />
      <ElTableColumn label="产品名称 / 规格" min-width="140">
        <template #default="{ row }"><TitleCell :title="row.products" :note="row.specifications" /></template>
      </ElTableColumn>
      <ElTableColumn label="颜色 / 材质" min-width="108">
        <template #default="{ row }"><ColorCell :task="row" /></template>
      </ElTableColumn>
      <ElTableColumn prop="quantity" label="排产数量" min-width="112" align="right" />
      <ElTableColumn prop="crafts" label="厂内工艺" min-width="96" />
      <ElTableColumn prop="date" :label="config.date" min-width="104" />
      <ElTableColumn label="作业进度" min-width="128">
        <template #default="{ row }">
          <StatusTag v-bind="taskJobStatus(row, wageSource)" />
          <span class="mt-2px block text-12px text-secondary" data-progress>
            完成进度 {{ taskProgress(row, wageSource) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="工价" min-width="128">
        <template #default="{ row }">
          <StatusTag v-bind="taskWageStatus(row, wageSource)" />
          <span class="mt-2px block text-12px text-secondary" data-wage>预计工价 {{ taskWage(row, wageSource) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="84" fixed="right" align="center">
        <template #default="{ row }">
          <WorkshopPlanTaskActions :task="row" :actions="actionsForTask(row)" />
        </template>
      </ElTableColumn>
      <template #empty>暂无符合条件的任务</template>
    </ListTable>

    <AppWindowDialog
      v-model="rosterOpen"
      :title="`员工管理：${config.workshop}`"
      :width="900"
      :height="680"
      destroy-on-close
    >
      <EmployeeRoster v-if="rosterOpen" :workshop-name="config.workshop" />
    </AppWindowDialog>
    <EmployeeAssignmentsDialog
      v-if="assignmentsOpen && canViewWorkReport && owned.isCurrent()"
      ref="assignments"
      v-model="assignmentsOpen"
      :category="config.category"
      :plan-categories="planCategories ?? []"
    />
    <AssignGuide
      v-if="assignGuiding && assignmentsOpen && assignments"
      :dialog="assignments"
      @close="assignGuiding = false"
    />
    <WageSchemeDetailDialog v-model="wageDetailVisible" :scheme-id="wageDetailSchemeId" />
    <AssemblyFinishedReceiptDialog
      v-if="finishedReceiptPlanId"
      :key="finishedReceiptPlanId"
      ref="finishedReceipt"
      :schedule-product-id="finishedReceiptPlanId"
      @submitted="receiptSubmitted = true"
      @closed="closeFinishedReceipt"
    />
    <FinishedGuide
      v-if="guiding && finishedReceipt"
      :key="`guide:${finishedReceiptPlanId}`"
      :receipt="finishedReceipt"
      :submitted="receiptSubmitted"
      @close="closeGuide"
    />
  </ListPage>
</template>
