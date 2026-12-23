<script setup lang="ts">
/** 原表外框：横竖都能滚动，表头和第一列固定。多级表头和合计行沿用原生表格 */
defineProps<{ label: string }>();
defineSlots<{ default: () => unknown }>();
</script>

<template>
  <div class="sheet-frame" tabindex="0" :aria-label="label"><slot /></div>
</template>

<style scoped lang="scss">
.sheet-frame {
  flex: 1;
  min-height: 0;
  overflow: auto;
  border-top: 1px solid var(--erp-color-border);

  :deep(table) {
    border-collapse: separate;
    border-spacing: 0;
    white-space: nowrap;
  }

  :deep(th),
  :deep(td) {
    height: 40px;
    padding: 4px 10px;
    border-right: 1px solid var(--erp-color-border);
    border-bottom: 1px solid var(--erp-color-border);
    background: var(--erp-color-surface);
    font-weight: 400;
    text-align: left;
  }

  :deep(thead) {
    position: sticky;
    z-index: 2;
    top: 0;
  }

  :deep(thead th) {
    height: 36px;
    background: var(--erp-color-surface-subtle);
    font-weight: 500;
    text-align: center;
  }

  :deep(tfoot) {
    position: sticky;
    z-index: 2;
    bottom: 0;

    th,
    td {
      background: var(--erp-color-surface-subtle);
      font-weight: 600;
    }
  }

  :deep(.is-fixed) {
    position: sticky;
    z-index: 1;
    left: 0;
    max-width: 220px;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  :deep(.is-money) {
    font-variant-numeric: tabular-nums;
    text-align: right;
  }

  :deep(.is-note) {
    min-width: 160px;
    max-width: 320px;
    white-space: normal;
  }

  :deep(small) {
    display: block;
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    line-height: 16px;
  }

  :deep(td button),
  :deep(th button) {
    color: var(--erp-color-selected-text);

    &:hover {
      text-decoration: underline;
    }
  }
}
</style>
