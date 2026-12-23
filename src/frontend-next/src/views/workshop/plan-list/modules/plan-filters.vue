<script setup lang="ts">
import ListFilters from '@/components/list/list-filters.vue';
import type { PlanList } from '../use-plan-list';
import PlanSearch from './plan-search.vue';

/** 车间页签和筛选；日期按本车间的计划节点筛选 */
defineProps<{
  tabs: PlanList['availablePlanTabs']['value'];
  activeTab: string;
  dateLabel: string;
  searchConditions: Record<string, unknown>;
  beforeLeave: PlanList['changePlan'];
}>();
const emit = defineEmits<{ search: []; reset: [] }>();
const search = defineModel<string>('search', { required: true });
const dateRange = defineModel<string[]>('dateRange', { required: true });

function changeDates(value: string[] | null) {
  dateRange.value = value ?? [];
  emit('search');
}
</script>

<template>
  <ElTabs v-if="tabs.length" class="plan-tabs" :model-value="activeTab" :before-leave="beforeLeave">
    <ElTabPane v-for="tab in tabs" :key="tab.routeName" :name="tab.routeName" :label="tab.label" />
  </ElTabs>
  <ListFilters label="筛选作业计划" @search="emit('search')" @reset="emit('reset')">
    <PlanSearch v-model="search" class="w-224px!" :conditions="searchConditions" @search="emit('search')" />
    <div class="flex-y-center gap-12px">
      <span class="text-secondary">{{ dateLabel }}</span>
      <ElDatePicker
        :model-value="dateRange"
        class="w-232px!"
        type="daterange"
        value-format="YYYY-MM-DD"
        :aria-label="dateLabel"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        @update:model-value="changeDates"
      />
    </div>
  </ListFilters>
</template>

<style scoped lang="scss">
.plan-tabs {
  flex: none;

  :deep(.el-tabs__header) {
    margin: 0;
    padding: 4px 20px 0;
  }

  :deep(.el-tabs__content) {
    display: none;
  }
}
</style>
