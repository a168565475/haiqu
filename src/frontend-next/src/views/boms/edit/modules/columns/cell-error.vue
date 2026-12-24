<script setup lang="ts">
/** 格子下面的一行小字：红色是填错了，黄色是提醒 */
defineProps<{ text?: string; warning?: boolean }>();
</script>

<template>
  <p v-if="text" class="cell-error" :class="{ 'is-warning': warning }" :role="warning ? 'note' : 'alert'">{{ text }}</p>
</template>

<style scoped lang="scss">
.cell-error {
  margin-top: 2px;
  color: var(--erp-color-danger);
  font-size: 12px;
  line-height: 16px;

  &.is-warning {
    color: var(--erp-color-warning);
  }
}
</style>
