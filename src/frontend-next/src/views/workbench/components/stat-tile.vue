<script setup lang="ts">
/** 一个统计数字：上面是名称，中间是数字，下面是口径。可以点开明细的传 clickable */
defineProps<{ title: string; clickable?: boolean; disabled?: boolean }>();
defineSlots<{ default: () => unknown; notes?: () => unknown }>();
</script>

<template>
  <component
    :is="clickable ? 'button' : 'div'"
    class="metric"
    :type="clickable ? 'button' : undefined"
    :disabled="clickable ? disabled : undefined"
  >
    <span class="font-500">{{ title }}</span>
    <span class="metric-values"><slot /></span>
    <span v-if="$slots.notes" class="flex flex-wrap gap-x-12px text-12px text-secondary"><slot name="notes" /></span>
  </component>
</template>

<style scoped lang="scss">
.metric {
  display: grid;
  align-content: start;
  gap: 4px;
  min-width: 0;
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  color: inherit;
  background: var(--erp-color-surface);
  text-align: left;
}

button.metric:not(:disabled) {
  cursor: pointer;

  &:hover {
    border-color: var(--erp-color-brand-light-5);
    background: var(--erp-color-hover);
  }
}

.metric-values {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 16px;

  :slotted(strong) {
    font-size: 24px;
    font-weight: 600;
    line-height: 32px;
    overflow-wrap: anywhere;
  }

  :slotted(strong small) {
    margin-left: 4px;
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    font-weight: 400;
  }
}
</style>
