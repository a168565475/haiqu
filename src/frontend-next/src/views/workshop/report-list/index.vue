<script setup lang="ts">
import { defineAsyncComponent, ref } from 'vue';
import { Plus, Refresh } from '@element-plus/icons-vue';
import ListPage from '@/components/list/list-page.vue';
import GuideEntry from '../guide/guide-entry.vue';
import PendingWorkReportDialog from '../work-reports/PendingWorkReportDialog.vue';
import ReportDetail from './modules/report-detail.vue';
import ReportFilters from './modules/report-filters.vue';
import ReportTable from './modules/report-table.vue';
import { useReportRecords } from './use-report-records';

const {
  contextLoading,
  workshopChoices,
  selectedWorkshopKey,
  selectedWorkshop,
  fixedWorkshop,
  activeWorkshopName,
  selectedTasks,
  selectedProducts,
  taskOptions,
  productOptions,
  optionsLoading,
  optionsError,
  searchOptions,
  changeTasks,
  changeWorkshop,
  activeFilters,
  reports,
  selectedReportId,
  selectedReport,
  reportPage,
  reportPageSize,
  reportTotal,
  reportLoading,
  errorMessage,
  selectReport,
  changePage,
  changePageSize,
  mayReport,
  canCreate,
  canEdit,
  applyFilters,
  resetFilters,
  createReport,
  editReport,
  refresh
} = useReportRecords();

/** 点了引导才加载 */
const PendingGuide = defineAsyncComponent(() => import('./pending-guide.vue'));
const pending = ref<InstanceType<typeof PendingWorkReportDialog>>();
const pendingGuiding = ref(false);
const extraGuides = [{ key: 'pending', title: '教我核实打卡报工' }];

function startPendingGuide() {
  pending.value?.openPending();
  pendingGuiding.value = true;
}
</script>

<template>
  <ListPage title="报工记录" data-testid="work-report-days">
    <template #actions>
      <ElButton :icon="Refresh" :loading="reportLoading" :disabled="contextLoading" @click="refresh">刷新</ElButton>
      <GuideEntry v-if="mayReport" :topics="['report']" :extras="extraGuides" @extra="startPendingGuide" />
      <PendingWorkReportDialog ref="pending" @confirmed="refresh" />
      <ElButton v-if="canCreate" type="primary" :icon="Plus" data-testid="create-work-report" @click="createReport">
        新增报工
      </ElButton>
    </template>
    <template #notice>
      <ElAlert v-if="optionsError" type="warning" :closable="false" show-icon :title="optionsError" />
    </template>
    <template #filters>
      <ReportFilters
        v-model:tasks="selectedTasks"
        v-model:products="selectedProducts"
        v-model:workshop-key="selectedWorkshopKey"
        :task-options="taskOptions"
        :product-options="productOptions"
        :options-loading="optionsLoading"
        :workshops="workshopChoices"
        :fixed="fixedWorkshop"
        :workshop-name="selectedWorkshop?.name"
        :loading="contextLoading"
        @search="searchOptions"
        @change-tasks="changeTasks"
        @change-workshop="changeWorkshop"
        @reset="resetFilters"
        @apply="applyFilters"
      />
    </template>

    <div v-if="errorMessage" class="flex-col-center flex-1 gap-12px p-24px" role="alert">
      <strong class="text-15px font-600">无法显示报工记录</strong>
      <p class="text-secondary">{{ errorMessage }}</p>
      <ElButton type="primary" @click="refresh">重新加载</ElButton>
    </div>
    <div v-else-if="!activeFilters" v-loading="contextLoading" class="flex-center flex-1 text-secondary">
      {{ contextLoading ? '正在读取报工记录' : '当前账号没有可查看的车间报工' }}
    </div>
    <div v-else class="records">
      <ReportTable
        class="border-r-1 border-line border-solid"
        :rows="reports"
        :selected-id="selectedReportId"
        :loading="reportLoading"
        :page="reportPage"
        :page-size="reportPageSize"
        :total="reportTotal"
        @select="selectReport"
        @change-page="changePage"
        @change-page-size="changePageSize"
      />
      <ReportDetail
        :report="selectedReport"
        :workshop-name="activeWorkshopName"
        :loading="reportLoading"
        :can-edit="Boolean(canEdit)"
        @edit="editReport"
      />
    </div>
    <PendingGuide v-if="pendingGuiding && pending" :dialog="pending" @close="pendingGuiding = false" />
  </ListPage>
</template>

<style scoped lang="scss">
.records {
  display: grid;
  min-height: 0;
  flex: 1;
  // 明细表列多，窄屏时左侧只留够看单号、日期和金额的宽度
  grid-template-columns: clamp(328px, 28%, 460px) minmax(0, 1fr);
}
</style>
