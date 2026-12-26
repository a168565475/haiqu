<script setup lang="ts" generic="Row extends { id: string }">
import { useTemplateRef } from 'vue';
import type { TableInstance } from 'element-plus';
import { PAGE_SIZES } from '@/hooks/use-list-page';

/** 统一表格外框：加载、空数据、报错重试和分页。列由页面用 ElTableColumn 写在默认插槽 */
defineProps<{
  rows: Row[];
  total: number;
  page: number;
  pageSize: number;
  loading: boolean;
  error: string;
  errorTitle: string;
  /** 整张表一次读完，不分页 */
  whole?: boolean;
}>();
const emit = defineEmits<{
  retry: [];
  'update:page': [page: number];
  'update:pageSize': [size: number];
}>();
defineSlots<{ default: () => unknown; empty: () => unknown }>();
defineOptions({ inheritAttrs: false });

const table = useTemplateRef<TableInstance>('table');
/** 占满整行的标题行要知道现在有几列 */
defineExpose({ columnCount: () => table.value?.columns.length ?? 1 });
</script>

<template>
  <div v-if="error" class="flex-col-center flex-1 gap-12px p-24px" role="alert">
    <strong class="text-15px font-600">{{ errorTitle }}</strong>
    <p class="text-secondary">{{ error }}</p>
    <ElButton type="primary" @click="emit('retry')">重新加载</ElButton>
  </div>
  <template v-else>
    <div class="min-h-0 flex-1">
      <ElTable
        ref="table"
        v-loading="loading"
        :data="rows"
        row-key="id"
        height="100%"
        :aria-busy="loading"
        v-bind="$attrs"
      >
        <slot />
        <template #empty>
          <div v-if="!loading" class="flex-col-center gap-8px py-40px"><slot name="empty" /></div>
          <span v-else></span>
        </template>
      </ElTable>
    </div>
    <footer class="h-56px flex-y-center shrink-0 justify-between px-20px">
      <span class="text-secondary">共 {{ total }} 条</span>
      <ElPagination
        v-if="!whole"
        :current-page="page"
        :page-size="pageSize"
        :total="total"
        :page-sizes="PAGE_SIZES"
        :pager-count="5"
        layout="sizes, prev, pager, next"
        @update:current-page="emit('update:page', $event)"
        @update:page-size="emit('update:pageSize', $event)"
      />
    </footer>
  </template>
</template>

<style scoped lang="scss">
.el-table {
  :deep(.cell) {
    padding: 0 10px;
  }

  :deep(.el-table__body td.el-table__cell) {
    height: 48px;
  }

  // 单元格有两行文字的表格加 class="is-two-line"
  &.is-two-line :deep(.el-table__body .cell) {
    padding-block: 9px;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 20px;
  }
}
</style>
