<script setup lang="ts">
/** 总单和明细表沿用共用组件，它们的面板、标题行和表格外观靠页面给，这里统一补上 */
defineSlots<{ default: () => unknown }>();
</script>

<template>
  <div class="order-content"><slot /></div>
</template>

<style scoped lang="scss">
.order-content {
  display: flex;
  min-width: 0;
  flex: none;
  flex-direction: column;
  gap: 12px;

  // 页面自己滚动，共用组件不再各滚各的
  :deep(.sewing-group-detail),
  :deep(.plan-detail),
  :deep(.plan-records) {
    display: flex;
    min-width: 0;
    flex-direction: column;
    gap: 12px;
    overflow: visible;
  }

  :deep(.panel) {
    min-width: 0;
    padding: 12px 16px 16px;
    border: 1px solid var(--erp-color-border);
    border-radius: var(--erp-radius-surface);
    background: var(--erp-color-surface);
  }

  :deep(.panel > .muted) {
    margin: 0 0 8px;
  }

  :deep(.panel > .tube-detail-table-wrap + .muted) {
    margin: 8px 0 0;
  }

  :deep(.section-heading) {
    display: flex;
    min-height: 32px;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 12px;
    margin-bottom: 8px;
  }

  :deep(.section-heading > div) {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }

  :deep(.panel h2) {
    font-size: 15px;
    font-weight: 600;
    line-height: 24px;
  }

  :deep(.panel > h2) {
    margin-bottom: 8px;
  }

  :deep(.el-button + .el-button) {
    margin-left: 0;
  }

  :deep(.muted) {
    color: var(--erp-color-text-secondary);
  }

  :deep(.plan-context) {
    margin: 0 0 12px;
  }

  :deep(.plan-context strong) {
    color: var(--erp-color-text-primary);
    font-weight: 500;
  }

  :deep(.plan-summary) {
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    padding-top: 12px;
  }

  :deep(.plan-summary strong) {
    font-size: 18px;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }

  :deep(.powder-members > summary) {
    padding: 4px 0;
  }

  :deep(.tube-detail-table-wrap) {
    min-width: 0;
    overflow: auto;
    background: var(--erp-table-body-fill);
  }

  :deep(.tube-detail-table) {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    table-layout: fixed;
  }

  :deep(.tube-detail-table th) {
    height: 40px;
    padding: 0 8px;
    border-bottom: 1px solid var(--erp-table-grid);
    color: var(--erp-table-header-text);
    background: var(--erp-table-header-fill);
    font-weight: 500;
    text-align: left;
    white-space: nowrap;
  }

  :deep(.tube-detail-table td) {
    height: 40px;
    padding: 4px 8px;
    border-bottom: 1px solid var(--erp-table-grid);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  :deep(.tube-detail-table tr:hover td) {
    background: var(--erp-table-hover);
  }

  :deep(.tube-detail-table .cell-text) {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  :deep(.tube-detail-table .num) {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  :deep(.tube-detail-table td.empty-cell) {
    height: 96px;
    color: var(--erp-color-text-secondary);
    text-align: center;
  }
}
</style>
