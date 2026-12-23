<script setup lang="ts">
import { RefreshLeft, Search } from '@element-plus/icons-vue';
import type { WorkReportProductOption, WorkReportTaskOption } from '@/types/workshopReporting';
import { productLabel } from '../report-format';
import type { WorkshopChoice } from '../report-scope';
import type { OptionKind } from '../use-report-options';

/** 报工记录筛选：读取范围期间和没有可看车间时整条停用 */
defineProps<{
  taskOptions: WorkReportTaskOption[];
  productOptions: WorkReportProductOption[];
  optionsLoading: Record<OptionKind, boolean>;
  workshops: WorkshopChoice[];
  /** 固定负责一个车间时只显示名称 */
  fixed: boolean;
  workshopName?: string;
  loading: boolean;
}>();
const tasks = defineModel<WorkReportTaskOption[]>('tasks', { required: true });
const products = defineModel<WorkReportProductOption[]>('products', { required: true });
const workshopKey = defineModel<string>('workshopKey', { required: true });
const emit = defineEmits<{
  search: [kind: OptionKind, query?: string];
  changeTasks: [];
  changeWorkshop: [];
  reset: [];
  apply: [];
}>();
</script>

<template>
  <div class="flex flex-wrap items-center gap-12px px-20px py-16px" role="group" aria-label="报工记录筛选">
    <ElSelect
      v-model="tasks"
      class="w-224px!"
      value-key="id"
      multiple
      filterable
      remote
      clearable
      collapse-tags
      collapse-tags-tooltip
      data-testid="work-report-task-filter"
      aria-label="生产任务单"
      placeholder="搜索生产任务单号"
      :disabled="loading || !workshopName"
      :loading="optionsLoading.tasks"
      :remote-method="(query: string) => emit('search', 'tasks', query)"
      @visible-change="(visible: boolean) => visible && emit('search', 'tasks')"
      @change="emit('changeTasks')"
    >
      <ElOption v-for="item in taskOptions" :key="item.id" :label="item.task_number" :value="item" />
    </ElSelect>
    <ElSelect
      v-model="products"
      class="w-224px!"
      value-key="id"
      multiple
      filterable
      remote
      clearable
      collapse-tags
      collapse-tags-tooltip
      data-testid="work-report-product-filter"
      aria-label="订单产品"
      placeholder="搜索产品编码或名称"
      :disabled="loading || !workshopName"
      :loading="optionsLoading.products"
      :remote-method="(query: string) => emit('search', 'products', query)"
      @visible-change="(visible: boolean) => visible && emit('search', 'products')"
    >
      <ElOption v-for="item in productOptions" :key="item.id" :label="productLabel(item)" :value="item" />
    </ElSelect>
    <div class="flex-y-center gap-8px" data-testid="work-report-workshop">
      <span class="text-secondary">车间</span>
      <ElSelect
        v-if="workshops.length && !fixed"
        v-model="workshopKey"
        class="w-144px!"
        data-testid="work-report-workshop-filter"
        aria-label="车间"
        placeholder="选择车间"
        :disabled="loading"
        @change="emit('changeWorkshop')"
      >
        <ElOption v-for="item in workshops" :key="item.key" :label="item.name" :value="item.key" />
      </ElSelect>
      <span v-else>{{ workshopName || '—' }}</span>
    </div>
    <div class="ml-auto flex gap-12px">
      <ElButton :icon="RefreshLeft" :disabled="loading || !workshopName" @click="emit('reset')">重置</ElButton>
      <ElButton type="primary" plain :icon="Search" :disabled="loading || !workshopName" @click="emit('apply')">
        查询
      </ElButton>
    </div>
  </div>
</template>
