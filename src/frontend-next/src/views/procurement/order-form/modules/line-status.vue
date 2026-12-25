<script setup lang="ts">
import { useOrderFormContext } from '../form-context';

/** 表格下方：填写进度和计价说明 */
const { isPreviewMode, lines, completeLineCount, pipePricingText } = useOrderFormContext();
</script>

<template>
  <div class="line-status" data-testid="purchase-line-status">
    <span v-if="isPreviewMode">已找到 {{ lines.length }} 项 · 当前仅预览</span>
    <span v-else-if="lines.length">已载入 {{ lines.length }} 项 · 已完整填写 {{ completeLineCount }} 项</span>
    <span v-else>请先选择打样单</span>
    <span>{{ pipePricingText }}</span>
  </div>
</template>

<style scoped lang="scss">
.line-status {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0 24px;
  padding: 6px 16px;
  border-top: 1px solid var(--erp-color-border);
  color: var(--erp-color-text-secondary);
}
</style>
