<script setup lang="ts">
import { PAGE_SIZES } from '@/hooks/use-list-page';
import { formatWageMoney } from '@/utils/wageMoney';
import TitleCell from '@/components/list/title-cell.vue';
import type { WorkReport } from '@/types/workshopReporting';

/** 左侧：一次报工一行，点一行看右侧明细 */
const props = defineProps<{
  rows: WorkReport[];
  selectedId: string;
  loading: boolean;
  page: number;
  pageSize: number;
  total: number;
}>();
const emit = defineEmits<{ select: [row: WorkReport]; changePage: [page: number]; changePageSize: [size: number] }>();

const rowClass = ({ row }: { row: WorkReport }) => (row.id === props.selectedId ? 'is-selected-report' : '');
</script>

<template>
  <section class="min-h-0 flex-col" aria-label="每次报工记录列表" data-testid="work-report-list">
    <div v-loading="loading" class="min-h-0 flex-1">
      <ElTable
        :data="rows"
        row-key="id"
        height="100%"
        class="report-table"
        :row-class-name="rowClass"
        @row-click="emit('select', $event)"
      >
        <ElTableColumn label="生产任务单号" min-width="108">
          <template #default="{ row }">
            <TitleCell :title="row.production_task.task_number" :note="row.product.name" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="生产日期" width="90" prop="production_date" />
        <ElTableColumn label="明细数" width="54" align="right" prop="line_count" />
        <ElTableColumn label="金额" min-width="72" align="right">
          <template #default="{ row }">
            <strong class="font-500">{{ formatWageMoney(row.total_amount) }}</strong>
          </template>
        </ElTableColumn>
        <template #empty>
          <span v-if="!loading" class="block py-40px">当前车间暂无报工记录</span>
          <span v-else></span>
        </template>
      </ElTable>
    </div>
    <footer class="shrink-0 px-20px py-12px">
      <ElPagination
        class="flex-wrap gap-y-4px"
        :current-page="page"
        :page-size="pageSize"
        :page-sizes="PAGE_SIZES"
        :total="total"
        :pager-count="5"
        layout="slot, sizes, prev, pager, next"
        @update:current-page="emit('changePage', $event)"
        @update:page-size="emit('changePageSize', $event)"
      >
        <span class="mr-auto text-secondary">共 {{ total }} 次报工</span>
      </ElPagination>
    </footer>
  </section>
</template>

<style scoped lang="scss">
.report-table {
  :deep(.cell) {
    padding: 0 6px;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 20px;
  }

  :deep(.el-table__row) {
    cursor: pointer;
  }

  :deep(.is-selected-report > td.el-table__cell) {
    background: var(--erp-color-selected);
  }

  :deep(.is-selected-report > td.el-table__cell:first-child) {
    box-shadow: inset 3px 0 0 var(--erp-color-brand);
  }
}
</style>
