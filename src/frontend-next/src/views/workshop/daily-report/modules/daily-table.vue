<script setup lang="ts">
import { computed } from 'vue';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import type { WorkshopDailyTable } from '@/types/workshopDailyReport';
import { dailyTables, displayDaily } from '../daily-columns';
import type { DailyColumn } from '../daily-columns';
import { useDailyTable } from '../use-daily-table';

const props = defineProps<{ report: WorkshopDailyTable; date: string; taskNumber: string }>();
const { rows, meta, loading, errorMessage, load } = useDailyTable(() => ({
  report: props.report,
  date: props.date,
  taskNumber: props.taskNumber
}));
const table = computed(() => dailyTables[props.report]);

const cellClass = (column: DailyColumn) => ({
  'font-500': column.field === 'task_number' || column.field === 'today'
});
</script>

<template>
  <section class="min-h-0 min-w-0 flex-col" :data-report="report" :aria-label="table.title" :aria-busy="loading">
    <header class="min-h-40px flex-y-center shrink-0 gap-12px px-20px">
      <h2 class="text-15px font-600 leading-24px">{{ table.title }}</h2>
      <span v-if="table.unitNote || table.note" class="text-secondary">{{ table.unitNote || table.note }}</span>
    </header>
    <div v-loading="loading" class="min-h-0 flex-1 border-t-1 border-line border-solid">
      <ElTable :data="rows" row-key="id" height="100%" class="daily-table">
        <ElTableColumn
          v-for="column in table.columns"
          :key="column.field"
          :label="column.label"
          :width="column.width"
          :min-width="column.minWidth"
          :align="column.numeric ? 'right' : 'left'"
          :show-overflow-tooltip="column.field !== 'color'"
        >
          <template #default="{ row }">
            <TaskColorSummary
              v-if="column.field === 'color' && row.products?.length"
              :products="row.products"
              :quantity-label="report === 'metal' ? '应做' : '订单量'"
            />
            <span v-else :class="cellClass(column)">{{ displayDaily(report, row, column) }}</span>
          </template>
        </ElTableColumn>
        <template #empty>
          <div v-if="errorMessage" class="flex-col-center gap-8px py-24px" role="alert">
            <span>{{ errorMessage }}</span>
            <ElButton @click="load()">重试</ElButton>
          </div>
          <span v-else>{{ loading ? '加载中…' : '没有匹配的任务单' }}</span>
        </template>
      </ElTable>
    </div>
    <footer v-if="meta && meta.total_pages > 1" class="h-56px flex-y-center shrink-0 justify-between px-20px">
      <span class="text-secondary">共 {{ meta.total }} 条</span>
      <ElPagination
        layout="prev, pager, next"
        :pager-count="5"
        :disabled="loading"
        :total="meta.total"
        :page-size="meta.page_size"
        :current-page="meta.page"
        @update:current-page="load"
      />
    </footer>
  </section>
</template>

<style scoped lang="scss">
.daily-table {
  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 20px;
  }
}
</style>
