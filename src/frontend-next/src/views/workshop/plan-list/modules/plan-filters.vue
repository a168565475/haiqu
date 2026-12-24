<script setup lang="ts">
import { computed } from 'vue';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import ListFilters from '@/components/list/list-filters.vue';
import type { PlanList } from '../use-plan-list';
import PlanSearch from './plan-search.vue';

/** 车间页签和筛选；日期按本车间的计划节点筛选 */
const props = defineProps<{
  tabs: PlanList['availablePlanTabs']['value'];
  activeTab: string;
  dateLabel: string;
  searchConditions: Record<string, unknown>;
  beforeLeave: PlanList['changePlan'];
  lateOnly: boolean;
}>();
const emit = defineEmits<{ search: []; reset: []; changeLate: [value: boolean] }>();
const search = defineModel<string>('search', { required: true });
const dateRange = defineModel<string[]>('dateRange', { required: true });

/** 每张计划有几张任务逾期；看不到报工的岗位判断不了，不显示也不能筛 */
const todos = useMenuTodoStore();
const lateOf = (tab: (typeof props.tabs)[number]) => todos.plans[tab.category];
const canFilterLate = computed(() => {
  const active = props.tabs.find(tab => tab.routeName === props.activeTab);
  return props.lateOnly || Boolean(active && lateOf(active) !== undefined);
});

function changeDates(value: string[] | null) {
  dateRange.value = value ?? [];
  emit('search');
}
</script>

<template>
  <ElTabs v-if="tabs.length" class="plan-tabs" :model-value="activeTab" :before-leave="beforeLeave">
    <ElTabPane v-for="tab in tabs" :key="tab.routeName" :name="tab.routeName">
      <template #label>
        {{ tab.label }}
        <span v-if="lateOf(tab)" class="plan-tabs__late" :title="`${lateOf(tab)} 张任务逾期`">{{ lateOf(tab) }}</span>
      </template>
    </ElTabPane>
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
    <ElCheckbox v-if="canFilterLate" :model-value="lateOnly" @update:model-value="emit('changeLate', Boolean($event))">
      只看逾期
    </ElCheckbox>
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

  &__late {
    min-width: 18px;
    margin-left: 6px;
    padding: 0 5px;
    border-radius: 9px;
    color: #fff;
    background: var(--erp-color-badge);
    font-size: 12px;
    font-variant-numeric: tabular-nums;
    line-height: 18px;
    text-align: center;
  }
}
</style>
