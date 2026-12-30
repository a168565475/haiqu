<script setup lang="ts">
import { formatQuantity } from '@/utils/format';

defineProps<{ value: number | null; prefix?: string }>();
</script>

<template>
  <span class="piece-count">
    <small v-if="prefix">{{ prefix }}</small>
    <b>{{ formatQuantity(value) }}</b>
    <small v-if="value !== null" class="piece-unit">件</small>
  </span>
</template>

<style scoped lang="scss">
.piece-count {
  display: inline-flex;
  align-items: baseline;
  justify-content: flex-end;
  gap: 3px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;

  b {
    font-weight: inherit;
  }

  small {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    font-weight: 400;
    letter-spacing: normal;
  }

  .piece-unit {
    flex: 0 0 1em;
    text-align: right;
  }
}
</style>
