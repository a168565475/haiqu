<script setup lang="ts">
import { onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { Search } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import CreateDialog from './modules/create-dialog.vue';
import TaskTable from './modules/task-table.vue';
import { useBomCreate } from './use-bom-create';
import { TASK_ROW_LIMIT } from './use-task-search';

const router = useRouter();
const {
  optionsLoading,
  keyword,
  searching,
  selectedProduct,
  taskRows,
  hasMoreTasks,
  searchTasks,
  historyKeyword,
  historyRows,
  historySearching,
  historyHasMore,
  selectedHistory,
  searchHistory,
  selectHistory,
  dialogVisible,
  submitting,
  creationMethod,
  quantityDifferenceReason,
  quantityDifference,
  copySummary,
  canSubmit,
  load,
  selectProduct,
  closeDialog,
  submit
} = useBomCreate();

onMounted(load);
</script>

<template>
  <section class="h-full min-h-0 flex-col" aria-label="新建 BOM">
    <header class="mb-12px flex-y-center shrink-0 justify-between">
      <h1 class="text-20px font-600 leading-28px">新建 BOM</h1>
      <ElButton @click="router.push({ name: 'boms' })">返回列表</ElButton>
    </header>

    <PagePanel class="fill-panel" title="选择生产任务单及产品" flush>
      <template #actions>
        <span v-if="hasMoreTasks" class="text-secondary">仅显示前 {{ TASK_ROW_LIMIT }} 条，可输入单号缩小范围</span>
        <ElInput
          :model-value="keyword"
          class="w-220px!"
          aria-label="搜索生产任务单号或产品"
          placeholder="搜索生产任务单号 / 产品"
          :prefix-icon="Search"
          clearable
          @update:model-value="searchTasks"
        />
      </template>
      <TaskTable :rows="taskRows" :loading="optionsLoading || searching" @select="selectProduct" />
    </PagePanel>

    <CreateDialog
      v-model:method="creationMethod"
      v-model:reason="quantityDifferenceReason"
      :visible="dialogVisible"
      :product="selectedProduct"
      :history-keyword="historyKeyword"
      :history-rows="historyRows"
      :history-searching="historySearching"
      :history-has-more="historyHasMore"
      :selected-history="selectedHistory"
      :copy-summary="copySummary"
      :quantity-difference="quantityDifference"
      :submitting="submitting"
      :can-submit="canSubmit"
      @close="closeDialog"
      @search-history="searchHistory"
      @select-history="selectHistory"
      @submit="submit"
    />
  </section>
</template>

<style scoped lang="scss">
.fill-panel {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;

  :deep(> div) {
    display: flex;
    min-height: 0;
    flex: 1;
    flex-direction: column;
  }
}
</style>
