<script setup lang="ts">
import { useTemplateRef } from 'vue';
import { useRoute } from 'vue-router';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { PurchaseOrderProductionTaskOption } from '@/types/purchaseOrder';
import { useOrderFormContext } from '../form-context';
import { sourceQuantityText } from '../use-product-selection';

/** 第一步：选生产订单或打样单 */
const {
  sourceTypeFilter,
  selectedTaskId,
  selectedTask,
  sourceTypeLabel,
  isSampleSource,
  productRows,
  visibleSourceOptions,
  optionsLoading,
  loadError,
  handleSourceTypeFilterChange,
  handleTaskSelection,
  refreshOptions
} = useOrderFormContext();

const route = useRoute();
const sourceSelect = useTemplateRef<SelectInstance>('sourceSelect');
// 从生产订单等页面带着来源进来时会自动选好，不用引导
useGuidedFields(
  [{ select: () => sourceSelect.value, filled: () => Boolean(selectedTaskId.value) }],
  () => !optionsLoading.value && !loadError.value && !Object.keys(route.query).length
);

const typeLabel = (task: PurchaseOrderProductionTaskOption) => (task.source_type === 'SAMPLE' ? '打样单' : '生产订单');

function sourceStatus(task: PurchaseOrderProductionTaskOption): { label: string; tone: StatusTone } {
  if (!task.can_create)
    return { label: task.source_status_display || task.status_display || '暂不可采购', tone: 'neutral' };
  if (task.source_type === 'SAMPLE') return { label: '待采购', tone: 'waiting' };
  return { label: task.source_status_display || '可采购', tone: 'done' };
}
</script>

<template>
  <PagePanel title="采购来源" note="选择订单，勾选要一起采购的产品" class="flex-none">
    <div class="flex flex-wrap gap-8px">
      <ElSelect
        v-model="sourceTypeFilter"
        class="type-filter"
        aria-label="采购来源类型"
        @change="handleSourceTypeFilterChange"
      >
        <ElOption label="全部来源" value="ALL" />
        <ElOption label="生产订单" value="PRODUCTION" />
        <ElOption label="打样单" value="SAMPLE" />
      </ElSelect>
      <ElSelect
        ref="sourceSelect"
        v-model="selectedTaskId"
        class="source-select"
        filterable
        clearable
        :loading="optionsLoading"
        placeholder="搜索来源单号"
        no-data-text="没有匹配的采购来源"
        data-testid="production-task-select"
        popper-class="order-form-source-popper"
        aria-label="选择采购来源"
        @change="handleTaskSelection"
      >
        <template #label>{{ selectedTask?.source_number }} · {{ sourceTypeLabel }}</template>
        <template #header>
          <div class="source-row text-12px text-secondary">
            <span>来源单号</span>
            <span>来源</span>
            <span>客户</span>
            <span>采购内容</span>
            <span>交期</span>
            <span>状态</span>
          </div>
        </template>
        <ElOption
          v-for="task in visibleSourceOptions"
          :key="task.id"
          :label="`${task.source_number} · ${typeLabel(task)} · ${task.customer_name}`"
          :value="task.id"
        >
          <div class="source-row" :data-task-id="task.id">
            <strong class="truncate font-500">{{ task.task_number }}</strong>
            <span>{{ typeLabel(task) }}</span>
            <span class="truncate" :title="task.customer_name">{{ task.customer_name || '—' }}</span>
            <span class="truncate">{{ sourceQuantityText(task) }}</span>
            <span>{{ task.delivery_date || '—' }}</span>
            <span><StatusTag v-bind="sourceStatus(task)" /></span>
          </div>
        </ElOption>
      </ElSelect>
      <ElButton @click="refreshOptions">刷新</ElButton>
    </div>
    <FactList
      v-if="selectedTask"
      class="source-facts"
      data-testid="selected-production-task-summary"
      :label-width="isSampleSource ? 56 : 84"
      :facts="[
        { label: '订单来源', value: sourceTypeLabel },
        { label: '客户', value: selectedTask.customer_name },
        { label: '交期', value: selectedTask.delivery_date },
        {
          label: isSampleSource ? '采购需求' : '待建需求产品',
          value: `${(isSampleSource ? selectedTask.demand_count : productRows.length) ?? 0} 项`
        }
      ]"
    />
    <p v-else class="mt-8px text-secondary">选择后显示采购来源、客户、交期和采购需求</p>
  </PagePanel>
</template>

<style scoped lang="scss">
.type-filter {
  width: 120px;
}

.source-select {
  width: 480px;
}

.source-facts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  margin-top: 12px;
}

.source-row {
  display: grid;
  grid-template-columns: 150px 64px minmax(0, 1fr) 130px 84px 96px;
  align-items: center;
  gap: 12px;
}

:global(.order-form-source-popper) {
  width: min(820px, calc(100vw - 48px));

  // 表头和下面各行左右对齐
  .el-select-dropdown__header {
    padding: 8px 20px;
  }

  .el-select-dropdown__item {
    padding: 0 20px;
  }
}
</style>
