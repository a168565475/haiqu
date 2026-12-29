<script setup lang="ts">
import { computed } from 'vue';
import { columnsWidth } from '../plan-columns';
import type { PlanColumn } from '../plan-types';

/**
 * 计划明细用的表格外壳：列宽固定、表头和第一列不随滚动移走。
 * 列随 BOM 变化、每款一个 tbody、还要按回车在同一列里往下走，所以用原生 table。
 */
const props = defineProps<{ columns: PlanColumn[]; label: string }>();
defineSlots<{ default: () => unknown }>();
const minWidth = computed(() => `${columnsWidth(props.columns)}px`);
</script>

<template>
  <div class="plan-grid">
    <table class="plan-table" :aria-label="label" :style="{ minWidth }">
      <colgroup>
        <col v-for="column in columns" :key="column.key" :style="{ width: `${column.width}px` }" />
      </colgroup>
      <thead>
        <tr>
          <th v-for="column in columns" :key="column.key" scope="col" :class="{ num: column.num }">
            {{ column.label }}
          </th>
        </tr>
      </thead>
      <slot />
    </table>
  </div>
</template>

<style scoped lang="scss">
.plan-grid {
  min-width: 0;
  overflow: auto;
  background: var(--erp-table-body-fill);
}

.plan-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;

  th {
    position: sticky;
    z-index: 2;
    top: 0;
    height: 40px;
    padding: 0 8px;
    border-bottom: 1px solid var(--erp-table-grid);
    color: var(--erp-table-header-text);
    background: var(--erp-table-header-fill);
    font-weight: 500;
    text-align: left;
    white-space: nowrap;

    &:first-child {
      z-index: 3;
      left: 0;
    }
  }

  :deep(td) {
    height: 44px;
    padding: 4px 8px;
    border-bottom: 1px solid var(--erp-table-grid);
    overflow-wrap: anywhere;
    background: var(--erp-table-body-fill);
  }

  // 产品那一列合成一格后，下面几行的第一个格子其实是第二列，不能固定
  :deep(td:first-child:not([colspan], .is-rest)) {
    position: sticky;
    z-index: 1;
    left: 0;
  }

  :deep(tr:hover td) {
    background: var(--erp-table-hover);
  }

  :deep(.num) {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  // 下一款的第一行用深一点的线隔开；只丝印一块裁片时每款只有一行，不必隔
  :deep(.product-lines + .product-lines:not(.is-single) > tr:first-child > td) {
    border-top: 1px solid var(--erp-color-control-border);
  }

  :deep(td.empty-cell) {
    height: 140px;
    color: var(--erp-color-text-secondary);
    text-align: center;
  }

  :deep(.muted) {
    color: var(--erp-color-text-secondary);
  }

  // 宽屏时列会变宽，输入框不跟着拉长
  :deep(.el-input) {
    width: 100%;
    max-width: 112px;
  }

  :deep(.el-date-editor.el-input) {
    max-width: 140px;
  }

  :deep(.el-select) {
    width: 100%;
    max-width: 200px;
  }

  :deep(.el-input__wrapper),
  :deep(.el-select__wrapper) {
    padding-right: 8px;
    padding-left: 8px;
  }

  :deep(.num .el-input__inner) {
    text-align: right;
  }

  :deep(.num .el-input__suffix) {
    margin-left: 4px;
  }
}
</style>
