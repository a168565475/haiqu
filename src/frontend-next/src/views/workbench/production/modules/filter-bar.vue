<script setup lang="ts">
import ListFilters from '@/components/list/list-filters.vue';
import type { ProductionDashboardStatus } from '@/types/productionDashboard';

defineProps<{ withDate: boolean }>();
const emit = defineEmits<{ search: []; reset: [] }>();
const form = defineModel<{ q: string; days: 3 | 7; status: ProductionDashboardStatus; production_date: string }>({
  required: true
});

const days = [
  { value: 7, label: '未来 7 天及逾期' },
  { value: 3, label: '未来 3 天及逾期' }
];
const statuses: Array<{ value: ProductionDashboardStatus; label: string }> = [
  { value: 'ALL', label: '全部状态' },
  { value: 'PENDING_VALIDATION', label: '待确认' },
  { value: 'READY', label: '已接单' },
  { value: 'IN_PRODUCTION', label: '生产中' },
  { value: 'PAUSED', label: '已暂停' },
  { value: 'COMPLETED', label: '已完成' }
];
</script>

<template>
  <ListFilters
    class="border-1 border-line rounded-8px border-solid bg-surface"
    label="生产工作台筛选"
    @search="emit('search')"
    @reset="emit('reset')"
  >
    <ElInput
      v-model="form.q"
      class="search-input"
      aria-label="查找任务"
      placeholder="任务编号或产品名称"
      autocomplete="off"
      clearable
    />
    <ElSelect v-model="form.days" aria-label="交期范围">
      <ElOption v-for="item in days" :key="item.value" :value="item.value" :label="item.label" />
    </ElSelect>
    <ElSelect v-model="form.status" aria-label="任务状态">
      <ElOption v-for="item in statuses" :key="item.value" :value="item.value" :label="item.label" />
    </ElSelect>
    <ElDatePicker
      v-if="withDate"
      v-model="form.production_date"
      class="date-input"
      aria-label="生产日期"
      type="date"
      value-format="YYYY-MM-DD"
      :clearable="false"
    />
  </ListFilters>
</template>

<style scoped>
.search-input {
  width: 224px;
}

:deep(.date-input) {
  width: 144px;
  flex: none;
}
</style>
