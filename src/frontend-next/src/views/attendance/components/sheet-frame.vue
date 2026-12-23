<script setup lang="ts">
import { useTemplateRef } from 'vue';

/** 一屏放不下的大表：表头固定，带 is-name 的列固定在左，带 is-end 的列固定在右 */
defineProps<{ label: string; busy?: boolean }>();
defineSlots<{ default: () => unknown }>();

const scroller = useTemplateRef<HTMLElement>('scroller');
defineExpose({ scroller });
</script>

<template>
  <div ref="scroller" class="sheet-frame" :aria-busy="busy">
    <table :aria-label="label"><slot /></table>
  </div>
</template>

<style scoped lang="scss">
.sheet-frame {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;

  table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    font-variant-numeric: tabular-nums;
  }

  :deep(:is(th, td)) {
    padding: 4px 8px;
    border-bottom: 1px solid var(--erp-table-border);
    background: var(--erp-color-surface);
    text-align: left;
    vertical-align: middle;
  }

  :deep(thead th) {
    position: sticky;
    z-index: 3;
    top: 0;
    height: 44px;
    background: var(--erp-table-header-background);
    font-weight: 600;
    white-space: nowrap;
  }

  :deep(.is-number) {
    text-align: right;
  }

  :deep(.is-name) {
    position: sticky;
    z-index: 2;
    left: 0;
    padding-left: 16px;
    border-right: 1px solid var(--erp-table-border);
  }

  :deep(.is-end) {
    position: sticky;
    z-index: 2;
    right: 0;
    border-left: 1px solid var(--erp-table-border);
  }

  :deep(thead :is(.is-name, .is-end)) {
    z-index: 4;
  }

  :deep(tbody tr:hover > td) {
    background: var(--erp-table-hover);
  }

  :deep(.el-input-number) {
    width: 100%;
  }
}
</style>
