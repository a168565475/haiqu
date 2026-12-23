<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import FormActions from '@/components/page/form-actions.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import BatchScheduleFillDialog from '@/components/productionScheduling/BatchScheduleFillDialog.vue';
import ProductionTaskSelectDialog from '@/components/productionScheduling/ProductionTaskSelectDialog.vue';
import SchedulePlanFields from '@/components/productionScheduling/SchedulePlanFields.vue';
import type { Draft } from './draft';
import { dateRange, uniqueText } from './draft';
import ProductTable from './modules/product-table.vue';
import { useScheduleForm } from './use-schedule-form';

const {
  isEditing,
  loading,
  loadError,
  saving,
  errorMessage,
  taskDialogVisible,
  changeTaskConfirmVisible,
  batchDialogVisible,
  selectedTasks,
  selectedRows,
  productRows,
  crafts,
  taskRows,
  selectedPlan,
  setSelected,
  selectTasks,
  openTaskDialog,
  confirmChangeTask,
  applyBatch,
  save,
  load,
  cancel
} = useScheduleForm();

const facts = computed(() => {
  const tasks = selectedTasks.value;
  if (!tasks.length) return [];
  return [
    { label: '生产任务单', value: uniqueText(tasks.map(task => task.task_number)) },
    { label: '交货日期', value: dateRange(tasks.map(task => task.delivery_date)) },
    { label: '下单日期', value: dateRange(tasks.map(task => task.order_date)) },
    { label: '业务员', value: uniqueText(tasks.map(task => task.salesperson_name)) },
    { label: '跟单员', value: uniqueText(tasks.flatMap(task => task.follower_names)) }
  ];
});

const submitText = computed(() => (isEditing.value ? '保存排产' : `批量生成排产（${selectedTasks.value.length}）`));
const saveNote = computed(() =>
  isEditing.value ? '本单保存不代表开工或入库。' : '每张生产任务单分别生成一张排产计划，保存不代表开工或入库。'
);

function setQuantity(item: Draft, value: number) {
  item.planned_quantity = value;
}
</script>

<template>
  <PageState :loading="loading || saving" :error="loadError" error-title="排产资料加载失败" @retry="load">
    <section class="h-full flex-col" aria-label="排产计划" data-testid="production-scheduling-form">
      <div class="min-h-0 flex-col flex-1 gap-12px overflow-auto pb-12px">
        <DetailHeader :title="isEditing ? '编辑排产' : '新增排产'" :facts="facts">
          <template v-if="!isEditing && selectedTasks.length" #actions>
            <ElButton @click="openTaskDialog">更换任务单</ElButton>
          </template>
        </DetailHeader>
        <ElAlert v-if="errorMessage" class="shrink-0" type="error" :title="errorMessage" show-icon :closable="false" />

        <div v-if="selectedTasks.length" class="plan-panel border-1 border-line rounded-8px border-solid bg-surface">
          <SchedulePlanFields
            v-for="task in selectedTasks"
            :key="task.id"
            v-model:start="task.planned_start_date"
            v-model:end="task.planned_end_date"
            :plan="selectedPlan(task)"
            :crafts="crafts"
            :selected-count="taskRows(task.id).length"
            :task-number="selectedTasks.length > 1 ? task.task_number : undefined"
            @change="Object.assign(task.sharedPlan, $event)"
          />
        </div>

        <PagePanel title="产品排产明细" :note="`已选 ${selectedRows.length} 项`" flush>
          <template v-if="selectedTasks.length > 1" #actions>
            <ElButton :disabled="!selectedRows.length" @click="batchDialogVisible = true">
              批量填入（已选择 {{ selectedRows.length }} 项）
            </ElButton>
          </template>
          <ProductTable
            :rows="productRows"
            :crafts="crafts"
            :show-task="selectedTasks.length > 1"
            @select="setSelected"
            @quantity="setQuantity"
          >
            <template #empty>
              <template v-if="!selectedTasks.length">
                <span>请先选择生产任务单</span>
                <ElButton type="primary" @click="openTaskDialog">选择任务单</ElButton>
              </template>
              <span v-else>所选任务单没有产品</span>
            </template>
          </ProductTable>
        </PagePanel>
      </div>

      <FormActions
        :submit-text="submitText"
        :submitting="saving"
        :disabled="!isEditing && !selectedTasks.length"
        @submit="save"
        @cancel="cancel"
      >
        <span class="mr-auto text-secondary">{{ saveNote }}</span>
      </FormActions>
    </section>

    <ProductionTaskSelectDialog v-model="taskDialogVisible" :selected-tasks="selectedTasks" @select="selectTasks" />
    <BatchScheduleFillDialog
      v-if="selectedTasks.length > 1"
      v-model="batchDialogVisible"
      :crafts="crafts"
      :selected-count="selectedRows.length"
      @apply="applyBatch"
    />
    <AppWindowDialog
      v-model="changeTaskConfirmVisible"
      title="确认更换任务单"
      :width="480"
      :height="200"
      destroy-on-close
    >
      <p>更换生产任务单后，当前排产明细将被清空。是否继续？</p>
      <template #footer>
        <ElButton @click="changeTaskConfirmVisible = false">取消</ElButton>
        <ElButton type="primary" @click="confirmChangeTask">继续更换</ElButton>
      </template>
    </AppWindowDialog>
  </PageState>
</template>

<style scoped lang="scss">
// 日期一行排六个，工艺另起一行；标签放在上方，宽屏时输入框不跟着拉长
.plan-panel {
  :deep(.schedule-plan-fields) {
    padding: 12px 16px 16px;
  }

  :deep(.schedule-plan-fields + .schedule-plan-fields) {
    border-top: 1px solid var(--erp-color-border);
  }

  :deep(.schedule-plan-fields h3) {
    font-size: 15px;
    font-weight: 600;
  }

  :deep(.plan-grid) {
    grid-template-columns: repeat(auto-fill, minmax(168px, 200px));
    gap: 12px 16px;
  }

  :deep(.plan-grid + .plan-grid) {
    grid-template-columns: repeat(auto-fill, minmax(256px, 280px));
    margin-top: 12px;
  }

  :deep(.plan-grid label) {
    grid-template-columns: minmax(0, 1fr);
    gap: 4px;
  }

  :deep(.plan-craft) {
    align-items: flex-end;
  }
}
</style>

<style lang="scss">
@use './modules/task-dialog';
</style>
